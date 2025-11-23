#!/usr/bin/env python3


###############################################################################
#                                                                             #
#              Reads font files and outputs metrics json data                 #
#         file based on the font metrics. Can include bitmaps bits.           #
#                                                                             #
###############################################################################

import argparse
import json
import math
import os.path
import struct
import sys
from enum import Enum

# Copyright (c) 2017 jneubrand
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.


class Features(Enum):
    # A simple enum which defines bitmasks & their corresponding values
    OFFSET_SIZE_MASK = 0b01
    OFFSET_SIZE_VALUES = {0: 4, 0b1: 2}
    ENCODING_MASK = 0b10
    ENCODING_VALUES = {0: 'bmp', 0b10: 'rle4'}


class FileReader():
    # A wrapper around the file class.
    # This is used to make byte counting less tedious.
    def __init__(self, fh):
        self.fh = fh
        self.bytes_read = 0

    def read(self, byte_amt):
        self.bytes_read += byte_amt
        return self.fh.read(byte_amt)

    def read_all(self):
        data = self.fh.read()
        self.bytes_read += len(data)
        return data


class FontReader:
    def __init__(self, include_bitmaps):
        if include_bitmaps:
            print('Bitmaps inclusion enabled')
            self.include_bitmaps = True
        else:
            print('Bitmaps inclusion disabled')
            self.include_bitmaps = False

    def get_bits_no_padding(self, bytes_iter: bytes, original_length: int) -> list[int]:
        bits: list[int] = []
        for byte in bytes_iter:
            byte_bits: list[int] = []
            byte_str = format(byte, '08b')
            for bit_str in byte_str:
                byte_bits.append(int(bit_str))
            bits.extend(reversed(byte_bits))
        return bits[:original_length]

    # The actual font reader.
    def read(self, fh):
        fh = FileReader(fh)

        # Read FontInfo

        (version,            # B
         max_height,         # B
         glyph_amt,          # H
         fallback_codepoint  # H
         ) = struct.unpack('<BBHH', fh.read(6))

        # Set defaults in case we're operating on earlier versions
        hash_table_size = 255
        codepoint_bytes = None
        size = None
        features = 0

        if version <= 1:
            raise Exception(f'font version {version} not supported')

        # if version >= 2:
        (hash_table_size,  # B
         codepoint_bytes   # B
         ) = struct.unpack('<BB', fh.read(2))

        if version >= 3:
            (size,     # B
             features  # B
             ) = struct.unpack('<BB', fh.read(2))

        offset_bytes = Features.OFFSET_SIZE_VALUES.value[
            features & (Features.OFFSET_SIZE_MASK.value)]

        # ----------------------------------------------------------------------

        # Read HashTable

        offset_table_data = []

        for _hash_iter in range(hash_table_size):
            (hash_value,           # B
             offset_table_size,    # B
             offset_table_offset,  # H
             ) = struct.unpack('<BBH', fh.read(4))
            offset_table_data += [{'hash': hash_value,
                                   'size': offset_table_size,
                                   'offset': offset_table_offset}]

        offset_table_data.sort(key=lambda x: x['offset'])

        # ----------------------------------------------------------------------

        # Read OffsetTable

        first_offset_item_offset = fh.bytes_read

        glyph_table_data = []

        for offset_list in offset_table_data:
            # This check can be commented out if a font file raises this exception
            if (offset_list['offset'] !=
                   fh.bytes_read - first_offset_item_offset):
               raise Exception('Offset item at incorrect offset')
            for codepoint_index in range(offset_list['size']):
                (codepoint,  # B or H, depending on codepoint_bytes
                 offset      # B or H, depending on features
                 ) = struct.unpack(
                    '<' +
                    ('H' if codepoint_bytes == 2 else 'I') +
                    ('H' if offset_bytes == 2 else 'I'),
                    fh.read(codepoint_bytes + offset_bytes))
                glyph_table_data += [{'codepoint': codepoint,
                                      'offset': offset}]

        # ----------------------------------------------------------------------

        # Read GlyphData

        glyph_data = fh.read_all()

        glyph_list = []

        for glyph in glyph_table_data:
            if (glyph['offset'] + 7) > len(glyph_data):
                raise Exception('Glyph offset too large.', glyph)
            (width,
             height,
             left,
             top,
             advance) = struct.unpack(
                '<BBbbb', glyph_data[glyph['offset']:glyph['offset'] + 5]) # 5 is header size

            if self.include_bitmaps:
                glyph_bitmap_data_size: int = math.ceil((width * height) / 8)
                glyph_bitmap_data = glyph_data[glyph['offset'] + 5:glyph['offset'] + 5 + glyph_bitmap_data_size]
                glyph_bitmap_bits = self.get_bits_no_padding(glyph_bitmap_data, width * height)
            else:
                glyph_bitmap_bits = []

            glyph_list += [{'character': chr(glyph['codepoint']),
                            'codepoint': glyph['codepoint'],
                            'width': width,
                            'height': height,
                            'left': left,
                            'top': top,
                            'advance': advance,
                            'bits': glyph_bitmap_bits}]

        # ----------------------------------------------------------------------

        glyph_list.sort(key=lambda a: a['codepoint'])

        print('Processed %d bytes.' % fh.bytes_read, file=sys.stderr)
        return {'line-height': max_height,
                'fallback': fallback_codepoint,
                'glyphs': glyph_list}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('files',
                        nargs='+',
                        help='files to be parsed')
    parser.add_argument('-ib', '--include-bitmaps', 
                        action='store_true',
                        help='add to include glyphs bitmap bits in output json')
    a = parser.parse_args()

    if not os.path.isdir('out'):
        os.mkdir('out')

    for f in a.files:
        data = {}
        with open(f, 'rb') as fh,\
            open(os.path.join('out', f'{f}.metrics.json'), 'w', encoding='utf-8') as out:
                r = FontReader(a.include_bitmaps)
                if (os.path.split(f)[-1]) in data:
                    print('file named', os.path.split(f)[-1],
                        'already processed; skipping')
                data[os.path.split(f)[-1]] = r.read(fh)
                json.dump(data, out, indent=2, ensure_ascii=False)
