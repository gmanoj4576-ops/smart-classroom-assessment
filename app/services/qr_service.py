"""
Pure-Python spec-compliant QR Code generator (Byte mode, ECC Level M, Versions 1-10)
with SVG and PNG output via Pillow.
"""

import io
from typing import List, Tuple

from PIL import Image, ImageDraw

# GF(256) tables with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11d)
GF_EXP = [0] * 512
GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    GF_EXP[_i] = _x
    GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    GF_EXP[_i] = GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return GF_EXP[GF_LOG[a] + GF_LOG[b]]


def _rs_generator_poly(nsym: int) -> List[int]:
    g = [1]
    for i in range(nsym):
        next_g = [0] * (len(g) + 1)
        factor = GF_EXP[i]
        for j, coef in enumerate(g):
            next_g[j] ^= coef
            next_g[j + 1] ^= _gf_mul(coef, factor)
        g = next_g
    return g


def _rs_encode(data: List[int], nsym: int) -> List[int]:
    gen = _rs_generator_poly(nsym)
    res = list(data) + [0] * nsym
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data):]


# Error Correction Level M parameters for Versions 1..10:
# (total_data_codewords, ec_codewords_per_block, group1_blocks, group1_data, group2_blocks, group2_data)
QR_M_SPEC = {
    1: (16, 10, 1, 16, 0, 0),
    2: (28, 16, 1, 28, 0, 0),
    3: (44, 26, 1, 44, 0, 0),
    4: (64, 18, 2, 32, 0, 0),
    5: (86, 24, 2, 43, 0, 0),
    6: (108, 16, 4, 27, 0, 0),
    7: (124, 18, 4, 31, 0, 0),
    8: (154, 22, 2, 38, 2, 39),
    9: (182, 22, 3, 36, 2, 37),
    10: (216, 26, 4, 43, 1, 44),
}

ALIGNMENT_POSITIONS = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}

# Precomputed 15-bit format info strings for ECC Level M (00) + mask 0..7, BCH + XOR 0x5412
FORMAT_BITS_M = [
    0b101010000010010,
    0b101000100100101,
    0b101111001111100,
    0b101101101001011,
    0b100010111111001,
    0b100000011001110,
    0b100111110010111,
    0b100101010100000,
]

# Precomputed 18-bit version info strings for Versions 7..10
VERSION_BITS = {
    7: 0b000111110010010100,
    8: 0b001000010110111100,
    9: 0b001001101010011001,
    10: 0b001010010011010011,
}


def _select_version(byte_len: int) -> int:
    for v in range(1, 11):
        total_cw = QR_M_SPEC[v][0]
        header_bits = 4 + (8 if v <= 9 else 16)
        usable_bytes = (total_cw * 8 - header_bits) // 8
        if byte_len <= usable_bytes:
            return v
    raise ValueError("Payload too long for QR Version 1-10")


def _encode_codewords(payload: bytes, version: int) -> List[int]:
    total_cw, ec_cw, g1_blocks, g1_data, g2_blocks, g2_data = QR_M_SPEC[version]
    bits: List[int] = []

    def push_bits(val: int, length: int) -> None:
        for i in range(length - 1, -1, -1):
            bits.append((val >> i) & 1)

    # Mode 0100 = Byte mode
    push_bits(0b0100, 4)
    push_bits(len(payload), 8 if version <= 9 else 16)
    for b in payload:
        push_bits(b, 8)

    max_bits = total_cw * 8
    term_len = min(4, max_bits - len(bits))
    push_bits(0, term_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw: List[int] = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for j in range(8):
            byte_val = (byte_val << 1) | bits[i + j]
        data_cw.append(byte_val)

    pad_bytes = [0xEC, 0x11]
    pad_idx = 0
    while len(data_cw) < total_cw:
        data_cw.append(pad_bytes[pad_idx % 2])
        pad_idx += 1

    # Split into blocks and compute RS ECC
    blocks: List[List[int]] = []
    ec_blocks: List[List[int]] = []
    pos = 0
    for _ in range(g1_blocks):
        blk = data_cw[pos:pos + g1_data]
        blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_cw))
        pos += g1_data
    for _ in range(g2_blocks):
        blk = data_cw[pos:pos + g2_data]
        blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_cw))
        pos += g2_data

    interleaved: List[int] = []
    max_data_len = max(len(b) for b in blocks)
    for i in range(max_data_len):
        for blk in blocks:
            if i < len(blk):
                interleaved.append(blk[i])
    for i in range(ec_cw):
        for eblk in ec_blocks:
            interleaved.append(eblk[i])
    return interleaved


def _build_base_matrix(version: int) -> Tuple[List[List[int]], List[List[bool]]]:
    size = version * 4 + 17
    matrix = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_module(r: int, c: int, val: int) -> None:
        matrix[r][c] = val
        reserved[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    if 0 <= dr <= 6 and 0 <= dc <= 6:
                        is_border = dr in (0, 6) or dc in (0, 6)
                        is_inner = 2 <= dr <= 4 and 2 <= dc <= 4
                        set_module(r, c, 1 if (is_border or is_inner) else 0)
                    else:
                        set_module(r, c, 0)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Alignment patterns
    centers = ALIGNMENT_POSITIONS[version]
    for r0 in centers:
        for c0 in centers:
            if (r0 <= 8 and c0 <= 8) or (r0 <= 8 and c0 >= size - 9) or (r0 >= size - 9 and c0 <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    is_dark = max(abs(dr), abs(dc)) in (0, 2)
                    set_module(r0 + dr, c0 + dc, 1 if is_dark else 0)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        if not reserved[6][i]:
            set_module(6, i, val)
        if not reserved[i][6]:
            set_module(i, 6, val)

    # Dark module
    set_module(4 * version + 9, 8, 1)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True

    # Reserve version info areas for v >= 7
    if version >= 7:
        vbits = VERSION_BITS[version]
        bit_idx = 0
        for i in range(6):
            for j in range(3):
                bit = (vbits >> bit_idx) & 1
                set_module(size - 11 + j, i, bit)
                set_module(i, size - 11 + j, bit)
                bit_idx += 1

    return matrix, reserved


def _apply_data_and_mask(matrix: List[List[int]], reserved: List[List[bool]], codewords: List[int], mask_id: int) -> List[List[int]]:
    size = len(matrix)
    grid = [row[:] for row in matrix]
    bitstream: List[int] = []
    for cw in codewords:
        for i in range(7, -1, -1):
            bitstream.append((cw >> i) & 1)

    def mask_fn(r: int, c: int) -> bool:
        if mask_id == 0:
            return (r + c) % 2 == 0
        if mask_id == 1:
            return r % 2 == 0
        if mask_id == 2:
            return c % 3 == 0
        if mask_id == 3:
            return (r + c) % 3 == 0
        if mask_id == 4:
            return (r // 2 + c // 3) % 2 == 0
        if mask_id == 5:
            return ((r * c) % 2 + (r * c) % 3) == 0
        if mask_id == 6:
            return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
        return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0

    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        row_range = range(size - 1, -1, -1) if upward else range(size)
        for row in row_range:
            for dc in (0, -1):
                c = col + dc
                if not reserved[row][c]:
                    bit = bitstream[bit_idx] if bit_idx < len(bitstream) else 0
                    bit_idx += 1
                    grid[row][c] = bit ^ (1 if mask_fn(row, c) else 0)
        col -= 2
        upward = not upward

    # Write format information bits (MSB is bit 14)
    fmt = FORMAT_BITS_M[mask_id]
    for i in range(15):
        bit = (fmt >> (14 - i)) & 1
        if i < 6:
            grid[8][i] = bit
        elif i < 8:
            grid[8][i + 1] = bit
        else:
            grid[8][size - 15 + i] = bit

        if i < 7:
            grid[size - 1 - i][8] = bit
        elif i < 9:
            grid[15 - i][8] = bit
        else:
            grid[14 - i][8] = bit

    return grid


def _penalty_score(grid: List[List[int]]) -> int:
    size = len(grid)
    score = 0
    # Rule 1: 5+ consecutive same-color modules
    for r in range(size):
        run_color = grid[r][0]
        run_len = 1
        for c in range(1, size):
            if grid[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    score += 3 + (run_len - 5)
                run_color = grid[r][c]
                run_len = 1
        if run_len >= 5:
            score += 3 + (run_len - 5)
    for c in range(size):
        run_color = grid[0][c]
        run_len = 1
        for r in range(1, size):
            if grid[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    score += 3 + (run_len - 5)
                run_color = grid[r][c]
                run_len = 1
        if run_len >= 5:
            score += 3 + (run_len - 5)
    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if grid[r][c + 1] == v and grid[r + 1][c] == v and grid[r + 1][c + 1] == v:
                score += 3
    # Rule 4: dark ratio
    dark = sum(sum(row) for row in grid)
    pct = (dark * 100) / (size * size)
    score += int(abs(pct - 50) // 5) * 10
    return score


def generate_qr_matrix(text: str) -> List[List[int]]:
    payload = text.encode("utf-8")
    version = _select_version(len(payload))
    codewords = _encode_codewords(payload, version)
    base, reserved = _build_base_matrix(version)

    best_grid = None
    best_score = 10**9
    for mask_id in range(8):
        candidate = _apply_data_and_mask(base, reserved, codewords, mask_id)
        sc = _penalty_score(candidate)
        if sc < best_score:
            best_score = sc
            best_grid = candidate
    assert best_grid is not None
    return best_grid


def generate_qr_svg(text: str, scale: int = 6, border: int = 4) -> str:
    matrix = generate_qr_matrix(text)
    size = len(matrix)
    dim = (size + border * 2) * scale
    paths: List[str] = []
    for r in range(size):
        for c in range(size):
            if matrix[r][c]:
                x = (c + border) * scale
                y = (r + border) * scale
                paths.append(f"M{x},{y}h{scale}v{scale}h-{scale}z")
    path_d = "".join(paths)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{dim}" height="{dim}" shape-rendering="crispEdges" role="img" aria-label="Exam Access QR Code">'
        f'<rect width="{dim}" height="{dim}" fill="#ffffff"/>'
        f'<path d="{path_d}" fill="#0f172a"/>'
        f'</svg>'
    )


def generate_qr_png_bytes(text: str, scale: int = 8, border: int = 4) -> bytes:
    matrix = generate_qr_matrix(text)
    size = len(matrix)
    dim = (size + border * 2) * scale
    img = Image.new("RGB", (dim, dim), "white")
    draw = ImageDraw.Draw(img)
    for r in range(size):
        for c in range(size):
            if matrix[r][c]:
                x0 = (c + border) * scale
                y0 = (r + border) * scale
                draw.rectangle([x0, y0, x0 + scale - 1, y0 + scale - 1], fill=(15, 23, 42))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
