
from pathlib import Path

from lxml import etree

# Replace this with the path to your downloaded XML file.
xml_path = Path("data.xml")

tree = etree.parse(str(xml_path))
root = tree.getroot()

namespace = {"ns": root.nsmap[None]}

print(f"XML root: {etree.QName(root).localname}")
print("-" * 50)

for index, period in enumerate(
    root.findall(".//ns:Period", namespace),
    start=1,
):
    start = period.findtext(
        "ns:timeInterval/ns:start",
        namespaces=namespace,
    )
    end = period.findtext(
        "ns:timeInterval/ns:end",
        namespaces=namespace,
    )
    resolution = period.findtext(
        "ns:resolution",
        namespaces=namespace,
    )
    positions = period.findall(
        ".//ns:Point/ns:position",
        namespace,
    )

    print(f"Period {index}")
    print(f"  Start: {start}")
    print(f"  End: {end}")
    print(f"  Resolution: {resolution}")
    print(f"  Number of points: {len(positions)}")
    print()
