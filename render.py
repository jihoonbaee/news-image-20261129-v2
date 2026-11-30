"""Offline broadsheet compositor, implemented with Python's standard library.

This includes a small TrueType outline reader, scan converter and PNG writer.
The first build reads installed Liberation typefaces. The PNG carries a compact
outline cache and its OFL notice, so later builds need only the shipped files.
"""
import base64
import functools
import hashlib
import json
import math
import struct
import sys
import zlib
from pathlib import Path

import content as editorial

HERE = Path(__file__).resolve().parent
SIDE = 1024
SS = 3
PAPER = (247, 244, 235)
BLACK = (22, 37, 43)
SCARLET = (165, 44, 35)
SLATE = (83, 99, 102)
HAIRLINE = (194, 195, 185)
LAND = (211, 222, 217)
GOLD = (238, 196, 92)


def png_parts(payload):
    offset = 8
    while offset < len(payload):
        amount = struct.unpack_from('>I', payload, offset)[0]
        name = payload[offset + 4:offset + 8]
        yield name, payload[offset + 8:offset + 8 + amount]
        offset += amount + 12


class OutlineReader:
    """Read the glyf-based sfnt subset needed for Latin newspaper typography."""
    def __init__(self, location):
        self.data = Path(location).read_bytes()
        number = self.u16(4)
        self.tables = {}
        for index in range(number):
            tag, _, offset, length = struct.unpack_from('>4sIII', self.data, 12 + index * 16)
            self.tables[tag.decode('ascii')] = (offset, length)
        head = self.tables['head'][0]
        self.em = self.u16(head + 18)
        self.long_locations = self.i16(head + 50) == 1
        self.metrics_count = self.u16(self.tables['hhea'][0] + 34)
        cmap = self.tables['cmap'][0]
        choices = []
        for index in range(self.u16(cmap + 2)):
            platform, encoding, jump = struct.unpack_from('>HHI', self.data, cmap + 4 + index * 8)
            if self.u16(cmap + jump) == 4:
                choices.append((platform == 3 and encoding == 1, cmap + jump))
        self.cmap = sorted(choices)[-1][1]

    def u16(self, offset):
        return struct.unpack_from('>H', self.data, offset)[0]

    def i16(self, offset):
        return struct.unpack_from('>h', self.data, offset)[0]

    def glyph_number(self, character):
        code = ord(character)
        base = self.cmap
        count = self.u16(base + 6) // 2
        ends = base + 14
        starts = ends + 2 * count + 2
        deltas = starts + 2 * count
        offsets = deltas + 2 * count
        for index in range(count):
            end = self.u16(ends + index * 2)
            if self.u16(starts + index * 2) <= code <= end:
                delta = self.i16(deltas + index * 2)
                jump = self.u16(offsets + index * 2)
                if jump == 0:
                    return (code + delta) & 65535
                address = offsets + index * 2 + jump + 2 * (code - self.u16(starts + index * 2))
                glyph = self.u16(address)
                return ((glyph + delta) & 65535) if glyph else 0
        raise ValueError('No glyph for ' + repr(character))

    @functools.lru_cache(maxsize=None)
    def contours(self, number):
        loca = self.tables['loca'][0]
        if self.long_locations:
            begin, finish = struct.unpack_from('>II', self.data, loca + 4 * number)
        else:
            begin, finish = (2 * v for v in struct.unpack_from('>HH', self.data, loca + 2 * number))
        if begin == finish:
            return []
        at = self.tables['glyf'][0] + begin
        total = self.i16(at)
        cursor = at + 10
        if total < 0:
            combined = []
            more = True
            while more:
                flags, child = struct.unpack_from('>HH', self.data, cursor)
                cursor += 4
                if flags & 1:
                    dx, dy = struct.unpack_from('>hh', self.data, cursor)
                    cursor += 4
                else:
                    dx, dy = struct.unpack_from('>bb', self.data, cursor)
                    cursor += 2
                if not flags & 2:
                    raise ValueError('Point-matched composite glyph unsupported')
                a, b, c, d = 1.0, 0.0, 0.0, 1.0
                if flags & 8:
                    a = d = self.i16(cursor) / 16384
                    cursor += 2
                elif flags & 64:
                    a, d = (self.i16(cursor + k) / 16384 for k in (0, 2))
                    cursor += 4
                elif flags & 128:
                    a, b, c, d = (self.i16(cursor + k) / 16384 for k in (0, 2, 4, 6))
                    cursor += 8
                for contour in self.contours(child):
                    combined.append([[a*x + c*y + dx, b*x + d*y + dy, on] for x, y, on in contour])
                more = bool(flags & 32)
            return combined
        if not total:
            return []
        ends = [self.u16(cursor + 2 * i) for i in range(total)]
        cursor += 2 * total
        instruction_size = self.u16(cursor)
        cursor += 2 + instruction_size
        flags = []
        while len(flags) <= ends[-1]:
            flag = self.data[cursor]
            cursor += 1
            flags.append(flag)
            if flag & 8:
                flags.extend([flag] * self.data[cursor])
                cursor += 1
        coordinates = []
        for short_bit, same_bit in ((2, 16), (4, 32)):
            current = 0
            axis = []
            for flag in flags:
                if flag & short_bit:
                    delta = self.data[cursor]
                    cursor += 1
                    if not flag & same_bit:
                        delta = -delta
                elif flag & same_bit:
                    delta = 0
                else:
                    delta = self.i16(cursor)
                    cursor += 2
                current += delta
                axis.append(current)
            coordinates.append(axis)
        result, start = [], 0
        for end in ends:
            result.append([[coordinates[0][i], coordinates[1][i], flags[i] & 1]
                           for i in range(start, end + 1)])
            start = end + 1
        return result

    def subset(self):
        repertoire = ''.join(chr(i) for i in range(32, 127)) + 'áéíóúÁÉÍÓÚñÑüÜ'
        glyphs = {}
        for character in repertoire:
            number = self.glyph_number(character)
            metric = self.tables['hmtx'][0] + 4 * min(number, self.metrics_count - 1)
            glyphs[character] = [self.u16(metric), self.contours(number)]
        return dict(em=self.em, glyphs=glyphs)


def typefaces():
    previous = HERE / 'entry.png'
    if previous.exists():
        for name, data in png_parts(previous.read_bytes()):
            if name == b'zTXt' and data.startswith(b'world-typefaces\x00\x00'):
                return json.loads(zlib.decompress(data.split(b'\x00', 2)[2]))
    directory = Path('/usr/share/fonts/truetype/liberation')
    definitions = [('body', 'LiberationSans-Regular.ttf'),
                   ('bold', 'LiberationSans-Bold.ttf'),
                   ('display', 'LiberationSerif-Bold.ttf')]
    fonts = {key: OutlineReader(directory / filename).subset() for key, filename in definitions}
    # Keep the source font license in the same accessible PNG metadata as the
    # subset, under new cache names. No font software is relicensed as MIT.
    notice = Path('/usr/share/doc/fonts-liberation/copyright').read_text()
    notice = notice.split('Files: debian/*')[0]
    fonts['license'] = notice
    return fonts


def flatten(contour):
    if not contour:
        return []
    points = list(contour)
    if points[0][2]:
        start = points.pop(0)[:2]
    elif points[-1][2]:
        start = points.pop()[:2]
    else:
        start = [(points[0][j] + points[-1][j]) / 2 for j in (0, 1)]
    points.append([*start, 1])
    output, current, index = [start], start, 0
    while index < len(points):
        point = points[index]
        if point[2]:
            current = point[:2]
            output.append(current)
            index += 1
        else:
            following = points[index + 1]
            end = following[:2] if following[2] else [(point[j] + following[j]) / 2 for j in (0, 1)]
            for step in range(1, 9):
                t = step / 8
                output.append([(1-t)**2*current[j] + 2*(1-t)*t*point[j] + t*t*end[j] for j in (0, 1)])
            current = end
            index += 2 if following[2] else 1
    return output


def scanlines(polygons):
    edges = [(a, b) for polygon in polygons for a, b in zip(polygon, polygon[1:] + polygon[:1]) if a[1] != b[1]]
    if not edges:
        return []
    low = math.floor(min(min(a[1], b[1]) for a, b in edges))
    high = math.ceil(max(max(a[1], b[1]) for a, b in edges))
    spans = []
    for y in range(low, high):
        sample = y + .5
        cuts = sorted(a[0] + (sample - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                      for a, b in edges if min(a[1], b[1]) <= sample < max(a[1], b[1]))
        for left, right in zip(cuts[0::2], cuts[1::2]):
            x0, x1 = math.ceil(left - .5), math.ceil(right - .5)
            if x0 < x1:
                spans.append((y, x0, x1))
    return spans


class Compositor:
    def __init__(self, fonts):
        self.fonts = fonts
        self.width = SIDE * SS
        self.rgb = bytearray(bytes(PAPER) * self.width * self.width)
        self.audit = []

    def span(self, y, x0, x1, colour):
        if 0 <= y < self.width:
            x0, x1 = max(0, x0), min(self.width, x1)
            if x0 < x1:
                at = 3 * (y * self.width + x0)
                self.rgb[at:at + 3*(x1-x0)] = bytes(colour) * (x1-x0)

    def box(self, x, y, width, height, colour):
        for yy in range(round(y*SS), round((y+height)*SS)):
            self.span(yy, round(x*SS), round((x+width)*SS), colour)

    def polygon(self, points, colour):
        for yy, xx, end in scanlines([[(x*SS, y*SS) for x, y in points]]):
            self.span(yy, xx, end, colour)

    def dot(self, x, y, radius, colour):
        self.polygon([(x + math.cos(t*math.pi/12)*radius,
                       y + math.sin(t*math.pi/12)*radius) for t in range(24)], colour)

    def rule(self, x, y, width, colour=HAIRLINE, thickness=.6):
        self.box(x, y, width, thickness, colour)

    def measure(self, text, size, face='body'):
        f = self.fonts[face]
        return sum(f['glyphs'][c][0] for c in text) * size / f['em']

    @functools.lru_cache(maxsize=4096)
    def glyph_spans(self, character, size, face):
        f = self.fonts[face]
        paths = [[(x*size*SS/f['em'], -y*size*SS/f['em']) for x, y in flatten(contour)]
                 for contour in f['glyphs'][character][1]]
        return scanlines(paths)

    def text(self, x, y, words, size, face='body', colour=BLACK, owner='furniture', field='', limit=None):
        width = self.measure(words, size, face)
        if limit is not None and width > limit + .01:
            raise ValueError(f'Text too wide: {words!r}: {width:.2f} > {limit}')
        pen, baseline = x, round((y + .82*size) * SS)
        bounds = [SIDE*SS, SIDE*SS, 0, 0]
        ink_count = 0
        for character in words:
            origin = round(pen*SS)
            for yy, xx, end in self.glyph_spans(character, size, face):
                self.span(baseline+yy, origin+xx, origin+end, colour)
                bounds[0] = min(bounds[0], origin+xx)
                bounds[1] = min(bounds[1], baseline+yy)
                bounds[2] = max(bounds[2], origin+end)
                bounds[3] = max(bounds[3], baseline+yy+1)
                ink_count += end - xx
            pen += self.fonts[face]['glyphs'][character][0] * size / self.fonts[face]['em']
        if ink_count == 0 or min(bounds) < 0 or max(bounds) > SIDE*SS:
            raise ValueError('Empty or clipped text: ' + words)
        self.audit.append(dict(text=words, x=x, y=y, size=size, face=face, colour=colour,
                               owner=owner, field=field, pixels=ink_count,
                               bounds=[round(v/SS, 3) for v in bounds]))
        return width

    def wrapped(self, x, y, words, size, width, owner, face='bold', leading=14):
        lines, pending = [], ''
        for word in words.split():
            trial = (pending + ' ' + word).strip()
            if self.measure(trial, size, face) > width and pending:
                lines.append(pending)
                pending = word
            else:
                pending = trial
        if pending:
            lines.append(pending)
        if len(lines) > 2:
            raise ValueError(f'Brief exceeds two lines: {words!r}: {lines}')
        for index, line in enumerate(lines):
            self.text(x, y+index*leading, line, size, face, owner=owner, field='copy', limit=width)
        return lines

    def downsample(self):
        final = bytearray(SIDE * SIDE * 3)
        stride = self.width * 3
        source = self.rgb
        target = 0
        for y in range(SIDE):
            top = y*SS*stride
            for x in range(SIDE):
                start = top+x*SS*3
                for c in range(3):
                    total = 0
                    for dy in range(SS):
                        at = start+dy*stride+c
                        total += source[at] + source[at+3] + source[at+6]
                    final[target+c] = (total + 4)//9
                target += 3
        return bytes(final)


def frontmatter(page):
    page.text(24, 7, 'GLOBAL DESK / AN INDEPENDENT DAILY IMAGE', 8.5, 'bold', SLATE)
    page.text(24, 16, editorial.EDITION_TITLE, 75, 'display', limit=620)
    page.text(708, 29, 'THE SUNDAY EDITION', 15, 'bold', SCARLET)
    page.text(708, 50, '49 dispatches / 19 coverage zones', 11.5)
    page.text(708, 65, 'Politics, people, money, science and sport', 10, colour=SLATE)
    page.box(24, 82, 976, 23, BLACK)
    page.text(36, 85.5, editorial.EDITION_DATELINE, 16, 'bold', PAPER)
    page.text(829, 89, 'ONE DAY / GLOBAL VIEW', 9, 'bold', GOLD)
    page.text(24, 111, '01 / SPAIN / ELECTION / 29 NOV / REPORTED', 9.3, 'bold', SCARLET,
              owner=editorial.SUNDAY_LEAD['key'], field='dateline')
    page.text(21, 122, "SPAIN'S RIGHT WINS", 41, 'display', owner=editorial.SUNDAY_LEAD['key'], field='headline', limit=645)
    page.text(21, 158, '186 OF 350', 48, 'display', owner=editorial.SUNDAY_LEAD['key'], field='headline')
    page.text(25, 202, 'Sánchez concedes after eight years. PP and Vox set to seek power.', 14, owner=editorial.SUNDAY_LEAD['key'], field='deck', limit=654)
    page.text(25, 220, 'Right-bloc total includes allied list. A coalition still has to be formed.', 11.5, colour=SLATE, owner=editorial.SUNDAY_LEAD['key'], field='caveat', limit=654)
    page.box(705, 116, 295, 116, (235, 229, 213))
    page.text(719, 123, 'THE MAJORITY', 11, 'bold', SCARLET)
    page.text(718, 137, '186', 48, 'display', SCARLET)
    page.text(805, 155, '/ 350 seats', 17)
    page.text(719, 184, '176 NEEDED TO GOVERN', 9, 'bold')
    page.box(719, 200, 264, 12, (202, 204, 194))
    page.box(719, 200, 264*186/350, 12, SCARLET)
    marker = 719+264*176/350
    page.box(marker, 196, 1, 20, BLACK)
    page.text(719, 218, 'Guardian closing update / CBS election report', 8.2, colour=SLATE)


def numbers(page):
    page.box(24, 244, 976, 56, BLACK)
    for index, (value, label, qualifier) in enumerate(editorial.CONTEXT_NUMBERS):
        x = 24+122*index
        if index:
            page.box(x, 253, .5, 38, (83, 98, 101))
        page.text(x+8, 248, value, 25 if len(value) < 8 else 23, 'display', PAPER, limit=109)
        page.text(x+8, 276, label, 7.5, 'bold', PAPER, limit=110)
        page.text(x+8, 287, qualifier, 7.5, colour=GOLD, limit=110)


def brief_grid(page):
    page.text(24, 307, 'THE SUNDAY FILE', 10, 'bold', SCARLET)
    page.text(237, 308, '48 BRIEFS / DATED REPORTS AND EVENTS / SOURCES BELOW EACH ITEM', 8.5, colour=SLATE)
    page.rule(24, 321, 976, BLACK, 1)
    for col in range(1, 4):
        page.box(24+244*col-7, 327, .5, 539, HAIRLINE)
    for index, item in enumerate(editorial.BRIEFS):
        # Columns read downward; each brief is numbered and independently dated.
        col, row = divmod(index, 12)
        x, y = 24+244*col, 328+row*45
        owner = item['key']
        left = f'{index+2:02d}  {item["place"]}'
        page.text(x, y, left, 8.1, 'bold', SCARLET, owner, 'place', limit=165)
        status = item['status']
        right_x = x+230-page.measure(status, 7.4, 'bold')
        page.text(right_x, y+.4, status, 7.4, 'bold', SCARLET if status == 'CLAIM' else SLATE, owner, 'status')
        page.wrapped(x, y+10.5, item['copy'], 13.0, 230, owner, leading=13.3)
        page.text(x, y+36.7, '29 NOV  /  '+item['outlet'], 8, colour=SLATE, owner=owner, field='source', limit=230)
        if row < 11:
            page.rule(x, y+45.1, 230, thickness=.35)


def world_footer(page):
    page.rule(24, 873, 976, BLACK, 1.4)
    page.text(24, 880, 'WHERE THE DAY CONNECTS', 9.5, 'bold')
    page.text(251, 881, '19 COVERAGE ZONES / SCHEMATIC', 7.8, colour=SLATE)
    origin_x, origin_y, width, height = 24, 897, 416, 78

    def project(lon, lat):
        return origin_x+(lon+180)/360*width, origin_y+(75-lat)/135*height

    coastlines = [
        [(-168,65),(-143,70),(-130,61),(-123,48),(-116,31),(-104,22),(-88,20),(-82,8),(-77,9),(-86,25),(-80,29),(-80,37),(-62,48),(-58,60),(-78,74),(-112,74)],
        [(-73,60),(-49,59),(-25,76),(-44,83),(-64,80)],
        [(-80,10),(-66,12),(-50,1),(-35,-6),(-40,-22),(-54,-34),(-68,-55),(-76,-47),(-71,-23),(-81,-4)],
        [(-11,36),(-8,50),(-1,58),(10,56),(22,71),(35,67),(43,56),(32,43),(20,35),(12,42),(3,43)],
        [(-17,35),(4,37),(24,31),(35,30),(45,12),(51,11),(43,-12),(33,-34),(18,-35),(11,-18),(2,5),(-15,14)],
        [(30,69),(58,72),(96,77),(130,70),(165,63),(179,52),(160,48),(147,42),(141,33),(127,38),(120,23),(107,9),(104,-3),(96,6),(86,21),(78,8),(67,24),(53,28),(43,12),(34,29),(43,42)],
        [(113,-22),(128,-12),(139,-17),(145,-14),(154,-28),(147,-39),(132,-35),(116,-34)],
        [(166,-34),(174,-41),(168,-47),(177,-40),(178,-36)],
        [(47,-14),(51,-15),(48,-25),(44,-24)],
        [(130,32),(137,34),(141,42),(145,44),(142,35)],
        [(96,3),(107,-6),(120,-8),(131,-4),(124,2),(116,7),(108,5)],
    ]
    for lat in (45, 0, -35):
        _, yy = project(0, lat)
        page.rule(origin_x, yy, width, (223, 226, 216), .35)
    for points in coastlines:
        page.polygon([project(*point) for point in points], LAND)
    label_positions = [(94,909),(154,957),(199,929),(200,895),(222,891),
                       (246,891),(257,934),(275,891),(297,898),(282,935),
                       (307,942),(323,916),(381,902),(353,949),(241,927),
                       (230,950),(278,958),(385,969),(429,951)]
    for index, (zone, label, lon, lat, dx, dy) in enumerate(editorial.COVERAGE_ZONES):
        x, y = project(lon, lat)
        page.dot(x, y, 2.3, SCARLET)
        # Numbers are offset from crowded Europe; all labels are in the key.
        end_x, end_y = label_positions[index]
        page.polygon([(x,y-.25),(end_x,end_y-.25),(end_x,end_y+.25),(x,y+.25)], SLATE)
        page.box(end_x-3, end_y-3, 11, 8, PAPER)
        page.text(end_x-2, end_y-3.5, str(index+1), 7.1, 'bold', BLACK, field='map-pin')
        key_col, key_row = divmod(index, 10)
        page.text(455+key_col*119, 891+key_row*8.2,
                  f'{index+1:02d} {label}', 7.2, 'bold', SLATE, field='map-key', limit=115)
    page.box(700, 881, .6, 91, HAIRLINE)
    page.text(716, 880, 'DAY FILE', 10, 'bold', SCARLET)
    for index, line in enumerate(editorial.DAY_FILE_LINES):
        page.text(716, 899+index*14.7, line, 8.2, 'bold' if index == 0 else 'body',
                  SLATE if index == 0 else BLACK, field='day-file', limit=284)
    page.rule(24, 981, 976, BLACK, 1.2)
    for index, (label, meaning) in enumerate(editorial.EVIDENCE_KEY):
        x = 24+244*index
        page.text(x, 989, label, 9, 'bold', SCARLET if label == 'CLAIM' else BLACK)
        page.text(x, 1002, meaning, 9, colour=SLATE, limit=231)


def chunk(name, data):
    return struct.pack('>I', len(data))+name+data+struct.pack('>I', zlib.crc32(name+data) & 0xffffffff)


def compressed_note(keyword, value):
    data = json.dumps(value, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    return chunk(b'zTXt', keyword.encode('ascii')+b'\0\0'+zlib.compress(data, 9))


def encode_image(rgb, fonts, audit):
    rows = []
    previous = bytes(SIDE*3)
    for y in range(SIDE):
        row = rgb[y*SIDE*3:(y+1)*SIDE*3]
        sub = bytes((v-(row[i-3] if i >= 3 else 0)) & 255 for i, v in enumerate(row))
        up = bytes((v-previous[i]) & 255 for i, v in enumerate(row))
        options = [(0, row), (1, sub), (2, up)]
        mode, filtered = min(options, key=lambda entry: sum(min(v, 256-v) for v in entry[1]))
        rows.append(bytes([mode])+filtered)
        previous = row
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>IIBBBBB', SIDE, SIDE, 8, 2, 0, 0, 0))
            +compressed_note('world-typefaces', fonts)+compressed_note('world-audit', audit)
            +chunk(b'IDAT', zlib.compress(b''.join(rows), 9))+chunk(b'IEND', b''))


def compose():
    page = Compositor(typefaces())
    frontmatter(page)
    numbers(page)
    brief_grid(page)
    world_footer(page)
    raw = page.downsample()
    audit = dict(edition=editorial.EDITION_DAY, brief_count=len(editorial.BRIEFS),
                 zones=len(editorial.COVERAGE_ZONES), supersampling=SS, spans=page.audit)
    payload = encode_image(raw, page.fonts, audit)
    if len(payload) > 1024*1024:
        raise ValueError('Image exceeds competition size ceiling')
    (HERE / 'entry.png').write_bytes(payload)
    (HERE / 'entry.png.b64').write_bytes(base64.b64encode(payload)+b'\n')
    print(json.dumps(dict(bytes=len(payload), dimensions=[SIDE, SIDE],
                          sha256=hashlib.sha256(payload).hexdigest(),
                          stories=1+len(editorial.BRIEFS), spans=len(page.audit))))


if __name__ == '__main__':
    compose()
