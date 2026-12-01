import uiautomator2 as u2
from pathlib import Path

d = u2.connect()

output_dir = Path("screens")
output_dir.mkdir(exist_ok=True)

print("Device:", d.info)
print("Current app:", d.app_current())

while True:
    name = input("Screen name (exit to quit): ").strip()

    if name == "exit":
        break

    xml = d.dump_hierarchy()

    (output_dir / f"{name}.xml").write_text(
        xml,
        encoding="utf-8"
    )

    print(f"Saved: {name}")