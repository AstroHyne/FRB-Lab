"""Export the FRB Lab guide with editable TeX. Never runs during a page build."""
import argparse
from pathlib import Path
import re
from xml.etree import ElementTree as ET

WEB = Path(__file__).resolve().parent
GUIDE = WEB.parent / "原理与参数.md"


def markdown(source):
    """Read the subset of HTML used by guide-source.html, preserving equation order."""
    formulas = []

    def protect(match):
        # Hide TeX operators such as '<' from the XML parser.
        formulas.append(match.group(1).strip())
        tag = "display" if match[0][1] == "[" else "inline"
        return f'<{tag} index="{len(formulas)-1}"/>'

    html = re.sub(r"\\\[(.*?)\\\]", protect, source, flags=re.S)
    html = re.sub(r"\\\((.*?)\\\)", protect, html, flags=re.S)
    root = ET.fromstring(f"<article>{html}</article>")

    def inline(node):
        if node.tag == "inline":
            return "$" + formulas[int(node.get("index"))] + "$"
        value = (node.text or "") + "".join(inline(c) + (c.tail or "") for c in node)
        if node.tag == "strong":
            return f"**{value}**"
        if node.tag == "a":
            return f'[{value}]({node.get("href")})'
        return value

    def title(node):
        return inline(node).strip().replace("\u3000", " ")

    def toc_link(link):
        section = root.find(f'section[@id="{link.get("href")[1:]}"]')
        heading = title(section.find("h2"))
        slug = re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")
        return f"- [{heading}](#{slug})"

    def table_rows(table):
        for row in table.iter("tr"):
            yield "| " + " | ".join(inline(cell) for cell in row) + " |"
            if row[0].tag == "th":
                align = {"": "---", "text-align:right": "---:", "text-align:left": ":---",
                         "text-align:center": ":---:"}
                yield "| " + " | ".join(align[cell.get("style", "")] for cell in row) + " |"

    def blocks(parent):
        for node in parent:
            if node.tag in ("h1", "h2", "h3"):
                yield "#" * int(node.tag[1]) + " " + title(node)
            elif node.tag in ("p", "strong"):
                yield inline(node)
            elif node.tag in ("section", "aside"):
                yield "".join(blocks(node)).removesuffix("\n")
            elif node.tag == "display":
                index = int(node.get("index"))
                yield "$$\n" + formulas[index] + "\n$$"
            elif node.tag == "ul":
                yield "\n".join("- " + inline(item) for item in node)
            elif node.get("class") == "table-scroll":
                yield "\n".join(table_rows(node.find("table")))
            elif node.tag == "dl":
                yield "\n".join(
                    f'- **{inline(item.find("dt"))}**　{inline(item.find("dd"))}'
                    for item in node
                )
            elif node.get("class") == "contents":
                yield "\n".join(toc_link(link) for link in node)
            elif node.get("class") == "recipes":
                for item in node:
                    label = inline(item.find("button")).removesuffix(" ↗")
                    yield f'**{label}**　{inline(item.find("p"))}'
            elif node.tag == "button" and parent.tag == "aside":
                continue  # Only the browser can load a preset.
            else:
                raise ValueError(f"Unhandled guide element {node.tag!r}")
            yield node.tail or ""

    return "".join(blocks(root))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare without writing.")
    args = parser.parse_args()
    result = markdown((WEB / "guide-source.html").read_text(encoding="utf-8"))
    if args.check:
        if GUIDE.read_text(encoding="utf-8") != result:
            raise SystemExit(f"{GUIDE} differs from the HTML source.")
    else:
        GUIDE.write_text(result, encoding="utf-8")
