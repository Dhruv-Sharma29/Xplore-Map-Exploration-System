import xml.etree.ElementTree as ET
from datetime import UTC, datetime

from xplore.geo.fix import Fix

# GPX has no accuracy field, only HDOP. accuracy ≈ HDOP × UERE, UERE ≈ 5 m for phone GNSS.
# ponytail: fixed UERE; swap for a vendor accuracy extension if a logger provides one.
UERE_M = 5.0


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_gpx(text: str | bytes) -> list[Fix]:
    """Parse track points from GPX 1.0/1.1. Points without a time are skipped.

    Stdlib expat (>= 2.4.1) does not resolve external entities and limits entity
    expansion, so this is safe on untrusted input; callers should still cap the size.
    """
    root = ET.fromstring(text)
    fixes: list[Fix] = []
    for el in root.iter():
        if _local(el.tag) != "trkpt":
            continue
        children = {_local(c.tag): (c.text or "").strip() for c in el}
        if not children.get("time"):
            continue
        hdop = children.get("hdop")
        fixes.append(
            Fix(
                t=datetime.fromisoformat(children["time"]).timestamp(),
                lat=float(el.attrib["lat"]),
                lon=float(el.attrib["lon"]),
                accuracy_m=float(hdop) * UERE_M if hdop else None,
            )
        )
    fixes.sort(key=lambda f: f.t)
    return fixes


def to_gpx(fixes: list[Fix], name: str = "track") -> str:
    """Serialise fixes back to GPX 1.1 (accuracy written as HDOP)."""
    pts = []
    for f in fixes:
        ts = datetime.fromtimestamp(f.t, UTC).isoformat().replace("+00:00", "Z")
        hdop = f"<hdop>{f.accuracy_m / UERE_M:.2f}</hdop>" if f.accuracy_m is not None else ""
        pts.append(f'<trkpt lat="{f.lat:.7f}" lon="{f.lon:.7f}"><time>{ts}</time>{hdop}</trkpt>')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<gpx version="1.1" creator="xplore" xmlns="http://www.topografix.com/GPX/1/1">'
        f"<trk><name>{name}</name><trkseg>{''.join(pts)}</trkseg></trk></gpx>\n"
    )
