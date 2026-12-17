#!/usr/bin/env python3
"""Generate scaled rectangular plans and approved offline models."""
import argparse
import hashlib
import html
import json
import math
import re
from pathlib import Path

EPSILON = 1e-8
EDGES = ('N', 'E', 'S', 'W')


def number(value):
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value))


def positive(value, limit=math.inf):
    return number(value) and 0 < value <= limit


def label(value, field):
    if not isinstance(value, str) or not value.strip() or re.search(
        r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]', value
    ):
        raise ValueError(f'{field} must be readable text')
    return value


def entries(value, field, required=False):
    if not isinstance(value, list) or (required and not value):
        raise ValueError(f'{field} must be {"a nonempty" if required else "a"} list')
    return value


def rect(item):
    values = [item[key] for key in ('x', 'y', 'w', 'd')]
    if not all(number(value) for value in values) or min(values[2:]) <= 0:
        raise ValueError('Rectangle requires finite coordinates and positive dimensions')
    return values


def inside(item, boundary):
    x, y, width, depth = rect(item)
    left, top, outer_width, outer_depth = rect(boundary)
    return (x >= left - EPSILON and y >= top - EPSILON
            and x + width <= left + outer_width + EPSILON
            and y + depth <= top + outer_depth + EPSILON)


def intersects(start, end, other_start, other_end):
    return min(end, other_end) - max(start, other_start) > EPSILON


def overlaps(first, second):
    x, y, width, depth = rect(first)
    left, top, other_width, other_depth = rect(second)
    return (intersects(x, x + width, left, left + other_width)
            and intersects(y, y + depth, top, top + other_depth))


def validate_openings(room, room_path, floor_height, errors, warnings):
    openings = entries(room.get('openings', []), f'{room_path} openings')
    if not any(opening.get('type') == 'door' for opening in openings):
        warnings.append(f'{room_path}: no door symbol')
    spans_by_edge = {}
    for opening in openings:
        edge, kind = opening['edge'], opening['type']
        offset, width = opening['offset'], opening['width']
        limit = room['w'] if edge in ('N', 'S') else room['d']
        if (edge not in EDGES or kind not in ('door', 'window') or not number(offset)
                or not positive(width) or offset < 0 or offset + width > limit + EPSILON):
            errors.append(f'{room_path}: invalid opening span or type')
            continue
        spans = spans_by_edge.setdefault(edge, [])
        if any(intersects(offset, offset + width, start, end) for start, end in spans):
            errors.append(f'{room_path}: overlapping openings on {edge} edge')
        spans.append((offset, offset + width))
        if 'sill' in opening or 'height' in opening:
            sill, height = opening.get('sill', 0), opening.get('height')
            if ('sill' in opening and not number(sill)) or (
                'height' in opening and not positive(height)
            ):
                errors.append(f'{room_path}: invalid opening height or sill')
            elif (sill < 0 or sill >= floor_height or (kind == 'door' and sill != 0)
                  or (height is not None and sill + height > floor_height + EPSILON)):
                errors.append(f'{room_path}: opening exceeds the floor height or has an invalid sill')


def validate(project):
    errors, warnings, schedules = [], [], []
    label(project['title'], 'Title')
    if project['unit'] not in ('ft', 'm'):
        raise ValueError('Unit must be ft or m')
    for field in ('north', 'road'):
        if project.get(field) is not None and project[field] not in EDGES:
            raise ValueError(f'{field} must be N, E, S or W when known')
    plot = dict(x=0, y=0, w=project['plot']['w'], d=project['plot']['d'])
    rect(plot)
    for floor in entries(project['floors'], 'Floors', required=True):
        name = label(floor['name'], 'Floor name')
        envelope = floor['envelope']
        _, _, width, depth = rect(envelope)
        if not inside(envelope, plot):
            errors.append(f'{name}: envelope outside plot')
        height = floor['height']
        if not positive(height):
            errors.append(f'{name}: invalid height')
            continue
        area, rows = 0, []
        rooms = entries(floor['rooms'], f'{name} rooms')
        for i, room in enumerate(rooms):
            room_name = label(room['name'], 'Room name')
            path = f'{name} / {room_name}'
            _, _, room_width, room_depth = rect(room)
            room_area = room_width * room_depth
            if not number(room_area):
                raise ValueError(f'{path}: area is too large')
            area += room_area
            rows.append(dict(room=room_name, width=room_width, depth=room_depth, area=round(room_area, 4)))
            if not inside(room, envelope):
                errors.append(f'{path}: outside envelope')
            color = room.get('color', '#E6DED1')
            if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
                errors.append(f'{path}: invalid color')
            for other in rooms[:i]:
                if overlaps(room, other):
                    errors.append(f'{path}: overlaps {other["name"]}')
            furniture = entries(room.get('furniture', []), f'{path} furniture')
            for j, item in enumerate(furniture):
                item_name = label(item.get('name', 'item'), 'Furniture name')
                if 'height' in item and not positive(item['height'], height):
                    errors.append(f'{path}: invalid furniture height for {item_name}')
                if not inside(item, room):
                    errors.append(f'{path}: furniture outside room: {item_name}')
                if any(overlaps(item, other) for other in furniture[:j]):
                    warnings.append(f'{path}: overlapping furniture footprints')
            validate_openings(room, path, height, errors, warnings)
        envelope_area = width * depth
        if not number(envelope_area) or not number(area):
            raise ValueError(f'{name}: area is too large')
        schedules.append(dict(floor=name, envelope_area=round(envelope_area, 4),
                              room_footprint=round(area, 4), unallocated=round(envelope_area - area, 4),
                              rooms=rows))
    return dict(errors=errors, warnings=warnings, unit=project['unit'] + '²', floors=schedules,
                manual_checks=['Access and door swings', 'Wall geometry and stair alignment',
                               'Window exposure and service stacking',
                               'Structural, fire, accessibility, local code and permits',
                               'Statutory area classification'])


def dimension(value):
    # Keep the JSON measurement's precision without adding a trailing .0.
    text = str(value)
    return text[:-2] if text.endswith('.0') else text


def segment(x, y, width, depth, edge, offset, length):
    if edge in ('N', 'S'):
        baseline = y + (depth if edge == 'S' else 0)
        return x + offset, baseline, x + offset + length, baseline
    baseline = x + (width if edge == 'E' else 0)
    return baseline, y + offset, baseline, y + offset + length


def make_svg(project):
    plot_width, plot_depth = project['plot']['w'], project['plot']['d']
    scale = min(650 / plot_width, 410 / plot_depth)
    if not positive(scale):
        raise ValueError('Plot dimensions cannot be drawn at a finite scale')
    width, depth = plot_width * scale, plot_depth * scale
    unit = project['unit']
    aim = min(plot_width, 105 / scale)
    increment = 10 ** math.floor(math.log10(aim))
    bar = max(increment * factor for factor in (1, 2, 5) if increment * factor <= aim)
    out = []

    def text(x, y, value, *, size=12, center=False, bold=False):
        anchor = 'middle' if center else 'start'
        weight = 'bold' if bold else 'normal'
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
                   f'font-weight="{weight}" stroke="white" stroke-width="3" '
                   f'paint-order="stroke">{html.escape(value)}</text>')

    def line(x1, y1, x2, y2, color, weight):
        out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                   f'stroke="{color}" stroke-width="{weight}"/>')

    def box(item, fill, stroke, dashed=False):
        x, y, w, d = rect(item)
        dash = ' stroke-dasharray="6 4"' if dashed else ''
        out.append(f'<rect x="{x*scale}" y="{y*scale}" width="{w*scale}" height="{d*scale}" '
                   f'fill="{fill}" stroke="{stroke}"{dash}/>')

    title = project['title']
    road = project.get('road')
    north = project.get('north')
    canvas_width = max(760, len(title) * 12 + 56)
    text(28, 27, title, size=19, bold=True)
    legend = f'Concept only — not for construction | {unit} | Dashed: plot | Green: door | Blue: window'
    if road is not None:
        legend += ' | Brown: road edge'
    text(28, 48, legend)
    next_floor = 89
    for floor in project['floors']:
        out.append(f'<g transform="translate(45,{next_floor})">')
        caption = f'{floor["name"]} | Plot {dimension(plot_width)} × {dimension(plot_depth)} {unit}'
        canvas_width = max(canvas_width, len(caption) * 8 + 90)
        text(0, -11, caption, size=13, bold=True)
        box(dict(x=0, y=0, w=plot_width, d=plot_depth), '#f8fafc', '#64748b', dashed=True)
        if road is not None:
            length = plot_width if road in ('N', 'S') else plot_depth
            line(*(value * scale for value in segment(0, 0, plot_width, plot_depth, road, 0, length)),
                 '#94643d', 3)
        box(floor['envelope'], '#f1f0ec', '#334155')
        labels, key = [], []
        for room in floor['rooms']:
            x, y, w, d = rect(room)
            box(room, room.get('color', '#E6DED1'), '#334155')
            for item in room.get('furniture', []):
                box(item, '#a8b1b7', '#59636a')
            for opening in room.get('openings', []):
                color = '#247e55' if opening['type'] == 'door' else '#318bc1'
                ends = segment(x, y, w, d, opening['edge'], opening['offset'], opening['width'])
                line(*(value * scale for value in ends), color, 4)
            dimensions = f'{dimension(w)} × {dimension(d)}'
            cx, cy = (x + w / 2) * scale, (y + d / 2) * scale
            if w * scale >= max(len(room['name']), len(dimensions)) * 6.5 and d * scale >= 28:
                labels.append((cx, cy - 3, room['name'], 11))
                labels.append((cx, cy + 10, dimensions, 10))
            else:
                index = len(key) + 1
                labels.append((cx, cy + 3, str(index), 10))
                key.append(f'{index}. {room["name"]} · {dimensions} {unit}')
        for cx, cy, value, size in labels:
            text(cx, cy, value, size=size, center=True)
        if north is not None:
            dx, dy = dict(N=(0, -1), E=(1, 0), S=(0, 1), W=(-1, 0))[north]
            ax, ay = width + 25, 25
            tip_x, tip_y = ax + dx * 17, ay + dy * 17
            line(ax - dx * 8, ay - dy * 8, tip_x, tip_y, '#111', 2)
            for side in (-1, 1):
                line(tip_x - dx * 6 - dy * side * 4, tip_y - dy * 6 + dx * side * 4,
                     tip_x, tip_y, '#111', 2)
            text(ax, ay + 33, 'N', size=11, center=True, bold=True)
        line(0, depth + 16, bar * scale, depth + 16, '#111', 3)
        text(0, depth + 31, f'{dimension(bar)} {unit}', size=10)
        for i, item in enumerate(key):
            text(0, depth + 50 + i * 15, item, size=11)
            canvas_width = max(canvas_width, len(item) * 7 + 90)
        out.append('</g>')
        next_floor += max(depth, 45) + 87 + len(key) * 15
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {canvas_width} {next_floor - 10}" '
            'font-family="Arial,sans-serif"><rect width="100%" height="100%" fill="white"/>'
            + ''.join(out) + '</svg>')


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def write_report(directory, report):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / 'validation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')


def viewer_html(canonical, fingerprint):
    assets = Path(__file__).resolve().parent.parent / 'assets'
    snippets = {
        'PROJECT_JSON': canonical.replace('<', '\\u003c'),
        'PLAN_SHA256': fingerprint,
        'THREE_JS': (assets / 'three.min.js').read_text(encoding='utf-8'),
        'ORBIT_JS': (assets / 'orbit-controls.js').read_text(encoding='utf-8'),
        'VIEWER_JS': (assets / 'viewer.js').read_text(encoding='utf-8'),
    }
    template = (assets / 'viewer-template.html').read_text(encoding='utf-8')
    return re.sub(r'__(PROJECT_JSON|PLAN_SHA256|THREE_JS|ORBIT_JS|VIEWER_JS)__',
                  lambda match: snippets[match[1]], template)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--approved-plan', metavar='SHA256', help='Saved fingerprint of the accepted 2D plan')
    parser.add_argument('--reviewed-draft', type=Path, help='Directory containing the displayed 2D plan and report')
    args = parser.parse_args()
    if (args.approved_plan is None) != (args.reviewed_draft is None):
        parser.error('3D export requires both the accepted fingerprint and its saved 2D draft')
    if any((args.output / name).exists() for name in ('plan.svg', 'viewer.html')):
        parser.error('Output folder already contains a drawing. Choose a new folder for this export.')

    try:
        project = json.loads(args.project.read_text(encoding='utf-8'))
        canonical = json.dumps(project, sort_keys=True, separators=(',', ':'), allow_nan=False)
        report = validate(project)
    except (AttributeError, KeyError, OSError, OverflowError, TypeError, ValueError) as error:
        report = dict(errors=[f'Invalid project data: {error}'], warnings=[])
    if report['errors']:
        write_report(args.output, report)
        parser.exit(1, 'Geometry errors: see validation.json\n')

    fingerprint = digest(canonical)
    report['plan_fingerprint'] = fingerprint
    if args.approved_plan is not None and args.approved_plan != fingerprint:
        parser.error('Project differs from the approved 2D plan. Present a revised 2D plan for approval.')
    try:
        svg = make_svg(project)
        svg_hash = digest(svg)
        report['svg_sha256'] = svg_hash
        if args.reviewed_draft is None:
            name, visual = 'plan.svg', svg
        else:
            review = json.loads((args.reviewed_draft / 'validation.json').read_text(encoding='utf-8'))
            reviewed_svg = (args.reviewed_draft / 'plan.svg').read_text(encoding='utf-8')
            if (review.get('errors') != [] or review.get('plan_fingerprint') != fingerprint
                    or review.get('svg_sha256') != svg_hash or digest(reviewed_svg) != svg_hash):
                parser.error('Saved drawing or report does not match this 2D revision.')
            name, visual = 'viewer.html', viewer_html(canonical, fingerprint)
    except (AttributeError, OSError, OverflowError, TypeError, ValueError) as error:
        parser.exit(1, f'Unable to export the drawing: {error}\n')
    write_report(args.output, report)
    with (args.output / name).open('x', encoding='utf-8', newline='\n') as output:
        output.write(visual)
    print(f'Created {name}')


if __name__ == '__main__':
    main()
