"""Maintainer-only. Rebuild the OFL-licensed display face with fonttools."""

from hashlib import sha256
from pathlib import Path
import sys

from fontTools import subset
from fontTools.ttLib import TTFont


def build(src, output):
    if (
        sha256(src.read_bytes()).hexdigest()
        != "b5f0d1a190a7f9b43c310a8850630af12553df32c4c050543f9059732d9b4c0a"
    ):
        raise ValueError("Expected NotoSansCJKsc-Bold.otf 2.004 (see assets/FONT.md)")
    font = TTFont(src, recalcTimestamp=False)
    chars = {n for n in font.getBestCmap() if n < 0x3100 or 0xFE10 <= n <= 0xFFEF}
    for n in font.getBestCmap():
        try:
            chr(n).encode("gb2312")
            chars.add(n)
        except UnicodeEncodeError:
            pass
    options = subset.Options()
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    options.layout_features = ["kern"]
    sub = subset.Subsetter(options=options)
    sub.populate(unicodes=chars)
    sub.subset(font)
    family = "Rally Display SC"
    ps = "RallyDisplaySC-Bold"
    names = {1: family, 3: "2.004;" + ps, 4: family + " Bold", 6: ps}
    for record in font["name"].names:
        if record.nameID in names:
            record.string = names[record.nameID].encode(record.getEncoding())
    cff = font["CFF "].cff
    cff.fontNames[0] = ps
    top = cff[0]
    top.FullName = family + " Bold"
    top.FamilyName = family
    for i, fd in enumerate(top.FDArray):
        fd.FontName = f"{ps}-{i}"
    font.save(output)


if __name__ == "__main__":
    build(
        Path(sys.argv[1]),
        Path(__file__).resolve().parents[1] / "assets/RallyDisplaySC-Bold.otf",
    )
