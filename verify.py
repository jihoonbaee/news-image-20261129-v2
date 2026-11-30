"""Validate the image, final visible glyphs, offline rebuild and Node contract."""
import ast
import base64
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import zlib

import content as ledger
import render as drawing

DIRECTORY = Path(__file__).resolve().parent


def inspect_png(data):
    assert data.startswith(bytes.fromhex('89504e470d0a1a0a'))
    assert len(data) <= 2**20
    cursor, identifiers, notes, compressed = 8, [], {}, bytearray()
    while cursor < len(data):
        assert cursor+12 <= len(data), 'Truncated chunk header'
        amount = struct.unpack_from('>I', data, cursor)[0]
        tag = data[cursor+4:cursor+8]
        end = cursor+12+amount
        assert end <= len(data), 'Truncated chunk payload'
        payload = data[cursor+8:end-4]
        checksum = struct.unpack_from('>I', data, end-4)[0]
        assert checksum == zlib.crc32(tag+payload) & 0xffffffff, 'Chunk CRC failure'
        identifiers.append(tag.decode('ascii'))
        if tag == b'IHDR':
            assert len(identifiers) == 1
            assert struct.unpack('>IIBBBBB', payload) == (1024,1024,8,2,0,0,0)
        elif tag == b'IDAT':
            compressed.extend(payload)
        elif tag == b'zTXt':
            keyword, remainder = payload.split(b'\0',1)
            assert remainder[0] == 0
            notes[keyword.decode()] = json.loads(zlib.decompress(remainder[1:]))
        elif tag == b'IEND':
            assert amount == 0 and end == len(data), 'Bad terminal marker'
        cursor = end
    assert identifiers[0] == 'IHDR' and identifiers[-1] == 'IEND'
    assert identifiers.count('IHDR') == identifiers.count('IEND') == 1
    decompressor = zlib.decompressobj()
    filtered = decompressor.decompress(compressed)+decompressor.flush()
    assert decompressor.eof and not decompressor.unused_data
    assert len(filtered) == 1024*(1+1024*3)
    rows, previous, at = [], bytearray(3072), 0
    for _ in range(1024):
        mode = filtered[at]
        row = bytearray(filtered[at+1:at+3073])
        at += 3073
        assert mode in (0,1,2)
        for x in range(3072):
            predictor = row[x-3] if mode == 1 and x >= 3 else previous[x] if mode == 2 else 0
            row[x] = (row[x]+predictor) & 255
        rows.append(bytes(row))
        previous = row
    return b''.join(rows), notes, identifiers


def verify_ink(raw, notes):
    """Reconstruct glyph coverage, then inspect those pixels in the decoded PNG.

    Metadata is a recipe, not proof: the recipe is checked against actual RGB.
    A blank page or a metadata-only story will fail this test.
    """
    page = drawing.Compositor(notes['world-typefaces'])
    by_owner = defaultdict(list)
    checked_pixels = 0
    spans = notes['world-audit']['spans']
    for item in spans:
        expected = defaultdict(int)
        pen = item['x']
        baseline = round((item['y']+.82*item['size'])*3)
        for char in item['text']:
            origin = round(pen*3)
            for yy, x0, x1 in page.glyph_spans(char, item['size'], item['face']):
                fy = (baseline+yy)//3
                for xx in range(origin+x0, origin+x1):
                    expected[(xx//3, fy)] += 1
            pen += page.fonts[item['face']]['glyphs'][char][0]*item['size']/page.fonts[item['face']]['em']
        seen = 0
        for (x,y), coverage in expected.items():
            assert 0 <= x < 1024 and 0 <= y < 1024
            if coverage < 5:
                continue
            actual = raw[(y*1024+x)*3:(y*1024+x)*3+3]
            tolerance = 255*(9-min(coverage,9))/9+1.5
            assert max(abs(a-b) for a,b in zip(actual,item['colour'])) <= tolerance, (
                'Text was obscured: '+item['text']+' at '+str((x,y)))
            seen += 1
        assert seen >= 2, 'No readable ink for '+item['text']
        by_owner[item['owner']].append(item)
        checked_pixels += seen
    for story in ledger.BRIEFS:
        actual = by_owner[story['key']]
        copy_lines = [s['text'] for s in actual if s['field'] == 'copy']
        assert ' '.join(copy_lines) == story['copy'], 'Missing or abbreviated story copy'
        assert any(s['field']=='source' and '29 NOV' in s['text'] for s in actual)
        assert any(s['field']=='status' and s['text']==story['status'] for s in actual)
    for first_index, first in enumerate(spans):
        for second in spans[first_index+1:]:
            a,b = first['bounds'], second['bounds']
            overlap = min(a[2],b[2])-max(a[0],b[0]), min(a[3],b[3])-max(a[1],b[1])
            assert min(overlap) <= 0, 'Overlapping text: '+first['text']+' / '+second['text']
    return len(spans), checked_pixels


def invoke(args, destination=None, cwd=None):
    environment = os.environ.copy()
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    if destination:
        environment['MAKEFUN_OUTPUT_DIR'] = str(destination)
    process = subprocess.run(args, cwd=cwd or DIRECTORY, env=environment,
                             capture_output=True, text=True, check=True, timeout=60)
    return process.stdout.strip()


def metadata_checks():
    readme = (DIRECTORY/'README.md').read_text()
    host = 'https://make.fun'
    competition = 'news-image-20261129'
    repository = 'jihoonbaee/news-image-20261129-v2'
    badge_paths = [f'/badge/{competition}.svg', f'/badge/{competition}/{repository}/rank.svg',
                   f'/badge/{competition}/{repository}/reward.svg']
    for path in badge_paths:
        pattern = r'\[!\[[^\]]*\]\('+re.escape(host+path)+r'\)\]\('+re.escape(host+'/bounty/'+competition)+r'\)'
        assert re.search(pattern, readme), 'Missing live linked badge: '+path
    assert 'shields.io' not in readme and '/bounties/' not in readme
    assert (DIRECTORY/'LICENSE').read_text().splitlines()[0] == 'SPDX-License-Identifier: MIT'
    ownership = json.loads((DIRECTORY/'.makefun/owner.json').read_text())
    assert ownership == {'wallet':'5htxBocFy4qjVYy8vM5SpERA6QXo5RFDLALuDoYkdLDe'}
    allowed = {'content','render'} | set(sys.stdlib_module_names)
    for filename in ('content.py','render.py','verify.py'):
        tree = ast.parse((DIRECTORY/filename).read_text())
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):
                assert all(name.name.split('.')[0] in allowed for name in node.names)
            elif isinstance(node,ast.ImportFrom):
                assert node.module.split('.')[0] in allowed
    assert len(ledger.BRIEFS) >= 46 and len(ledger.COVERAGE_ZONES) >= 13
    assert all(s['day'] == '2026-11-29' and s['link'].startswith('https://') for s in ledger.BRIEFS)
    assert len({s['key'] for s in ledger.BRIEFS}) == len(ledger.BRIEFS)
    assert all(s['status'] in {v[0] for v in ledger.EVIDENCE_KEY} for s in ledger.BRIEFS)
    assert not list(DIRECTORY.rglob('__pycache__'))


def main():
    metadata_checks()
    before = (DIRECTORY/'entry.png').read_bytes()
    pixels, notes, chunks = inspect_png(before)
    text_count, ink_pixels = verify_ink(pixels, notes)
    assert len([v for v in notes['world-audit']['spans'] if v['field']=='map-pin']) == 19
    assert len([v for v in notes['world-audit']['spans'] if v['field']=='map-key']) == 19
    encoded = (DIRECTORY/'entry.png.b64').read_bytes()
    assert encoded.endswith(b'\n') and encoded.count(b'\n') == 1
    assert base64.b64encode(before)+b'\n' == encoded
    assert base64.b64decode(encoded[:-1], validate=True) == before
    rebuilt = []
    for _ in range(2):
        invoke([sys.executable,'-B','-S',str(DIRECTORY/'render.py')])
        rebuilt.append((DIRECTORY/'entry.png').read_bytes())
    assert rebuilt == [before,before], 'Offline renderer changed the bytes'
    node_checks = []
    for run in range(2):
        with tempfile.TemporaryDirectory(prefix='world-v2-', dir='/tmp/opencode') as scratch:
            folder = Path(scratch)
            invoke(['node',str(DIRECTORY/'main.ts')], folder, folder)
            obtained = (folder/'entry.png').read_bytes()
            assert obtained == before, 'Runtime differs from shipped image'
            node_checks.append(hashlib.sha256(obtained).hexdigest())
    result = dict(result='PASS', dimensions=[1024,1024], png_bytes=len(before),
                  base64_bytes=len(encoded), sha256=hashlib.sha256(before).hexdigest(),
                  sunday_briefs=len(ledger.BRIEFS), unique_stories=1+len(ledger.BRIEFS),
                  coverage_zones=len(ledger.COVERAGE_ZONES), map_pins=19,
                  text_spans=text_count, final_glyph_pixels_checked=ink_pixels,
                  all_brief_text_visible=True, no_text_overlap=True,
                  two_offline_renders_identical=True, two_node_outputs_identical=True,
                  node_working_directory_independent=True, png_crc_and_decode=True,
                  canonical_base64=True, standard_library_only=True,
                  runtime_hashes=node_checks, png_chunks=chunks,
                  python=sys.version.split()[0], node=invoke(['node','--version']),
                  limits='Local artifact checks; no server grade or independent worldwide first-publication audit.')
    print(json.dumps(result,indent=2))


if __name__ == '__main__':
    main()
