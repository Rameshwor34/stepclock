"""How many faces does the blur miss? A person marks the faces, this counts.

1. python scripts/blur_check.py take FOLDER CLIP [CLIP ...] --pictures 300
   Takes pictures at even distances from clips whose licence allows it, notes where the program
   would hide a face, and writes FOLDER/mark.html.
2. Open mark.html in a browser. Click on every face that you can see, also turned, small and in
   mirrors. The page does not show what the program found, so that it cannot lead you.
   Save the marks as FOLDER/marks.json. 300 pictures take about an hour.
3. python scripts/blur_check.py count FOLDER
   Says how many of the marked faces stay visible, with the range that chance leaves, for all
   faces and by their size and clip.

The numbers hold for clips like these and for this version of the blur. Write both next to them.
"""
import argparse
import json
import math
from pathlib import Path

MARGIN = .35                # as in obscure() of stepclock/ingest/blur.py
SIZES = ((0, "below 2% of the picture"), (.02, "2 to 5%"),
         (.05, "5 to 15%"), (.15, "larger than 15%"))
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Mark the faces</title>
<style>body{font:16px system-ui;margin:12px;max-width:1300px}
#p{position:relative;display:inline-block}
img{max-width:100%;max-height:80vh;display:block}
#p i{position:absolute;border:2px solid #e60;
transform:translate(-50%,-50%);border-radius:50%}
button{font:inherit;padding:6px 12px}</style>
<p>Press the mouse in the middle of each face and pull to its edge. Click a mark to remove it.
Keys: <b>→</b> next, <b>←</b> back. <span id="n"></span>
<button id="save">Save marks.json</button></p>
<div id="p"><img id="i" alt="" draggable="false"></div>
<script>
const files=FILES, key="marks:"+files.length+files[0];
const marks=JSON.parse(localStorage.getItem(key)??"{}"); let at=0, from=null;
const p=document.getElementById("p"), img=document.getElementById("i");
function draw(){img.src=files[at];marks[files[at]]??=[];
 p.querySelectorAll("i").forEach(e=>e.remove());
 for(const m of marks[files[at]]){const e=document.createElement("i"),s=e.style;
  s.left=100*m[0]+"%";s.top=100*m[1]+"%";s.width=s.height=2*m[2]*img.clientHeight+"px";
  e.onpointerdown=x=>{x.stopPropagation();
   marks[files[at]]=marks[files[at]].filter(o=>o!==m);keep()};p.append(e)}
 document.getElementById("n").textContent=`Picture ${at+1} of ${files.length}.`}
function keep(){localStorage.setItem(key,JSON.stringify(marks));draw()}
const spot=e=>{const b=img.getBoundingClientRect();
 return[(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height,b]};
img.onpointerdown=e=>{from=spot(e)};
addEventListener("pointerup",e=>{if(!from)return;const[x,y,b]=spot(e);
 const r=Math.max(.005,Math.hypot((x-from[0])*b.width,(y-from[1])*b.height)/b.height);
 marks[files[at]].push([from[0],from[1],r].map(n=>+n.toFixed(4)));from=null;keep()});
img.onload=()=>draw.once!==at&&(draw.once=at,draw());
addEventListener("keydown",e=>{const d={ArrowRight:1,ArrowLeft:-1}[e.key];
 if(d){at=Math.min(files.length-1,Math.max(0,at+d));draw()}});
document.getElementById("save").onclick=()=>{const a=document.createElement("a");
 const seen=Object.fromEntries(Object.entries(marks).filter(([k])=>files.includes(k)));
 a.href=URL.createObjectURL(new Blob([JSON.stringify(seen)]));a.download="marks.json";a.click()};
draw();</script></html>
"""


def take(folder: Path, clips, pictures: int, model: str):
    import cv2

    from stepclock.ingest import blur
    from stepclock.ingest.pictures import reading
    from stepclock.ingest.probe import probe
    folder.mkdir(parents=True)              # never over marks that somebody made
    detect, found, each = blur.detector(model), {}, math.ceil(pictures / len(clips))
    for n, clip in enumerate(map(Path, clips), 1):
        every, due = probe(clip).seconds / each, 0.
        with reading(clip) as frames:
            for now, image, _, boxes in blur.steady(frames, detect):
                if float(now) >= due and len(found) < n * each:
                    name = f"{n:02d}-{len(found):04d}.jpg"
                    cv2.imwrite(str(folder / name), image, [cv2.IMWRITE_JPEG_QUALITY, 92])
                    h, w = image.shape[:2]
                    found[name] = {"clip": clip.name, "boxes": [
                        [float(b[0] / w), float(b[1] / h), float(b[2] / w), float(b[3] / h)]
                        for b in boxes]}
                    due += every
    (folder / "found.json").write_text(json.dumps({"version": blur.VERSION, "pictures": found}),
                                       encoding="utf-8")
    (folder / "mark.html").write_text(PAGE.replace("FILES", json.dumps(sorted(found))),
                                      encoding="utf-8")
    print(f"{len(found)} pictures. Now open {folder / 'mark.html'}")


def hidden(x: float, y: float, boxes) -> bool:
    """Does the middle of this face lie in a place that is made unreadable?"""
    return any(bx - MARGIN * w <= x <= bx + (1 + MARGIN) * w
               and by - MARGIN * h <= y <= by + (1 + MARGIN) * h for bx, by, w, h in boxes)


def between(missed: int, all_: int, z=1.96) -> tuple[float, float]:
    """Wilson's range for a share, in percent. It is honest also for 0 of 20."""
    if not all_:
        return 0., 100.
    p, n = missed / all_, all_
    middle, wide = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    all_of_it = 1 + z * z / n
    return 100 * max(0., (middle - wide) / all_of_it), 100 * min(1., (middle + wide) / all_of_it)


def count(folder: Path) -> list[tuple[str, int, int]]:
    """[(which faces, how many, how many stay visible)]"""
    found = json.loads((folder / "found.json").read_text(encoding="utf-8"))
    marks = json.loads((folder / "marks.json").read_text(encoding="utf-8"))
    if missing := sorted(set(found["pictures"]) - set(marks)):
        raise SystemExit(f"{len(missing)} pictures were not looked at, such as {missing[0]}")
    faces = [(found["pictures"][name]["clip"], 2 * r,
              not hidden(x, y, found["pictures"][name]["boxes"]))
             for name, some in marks.items() if name in found["pictures"] for x, y, r in some]
    rows = [("all", faces)]
    for i, (least, name) in enumerate(SIZES):
        most = SIZES[i + 1][0] if i + 1 < len(SIZES) else math.inf
        rows.append((f"height {name}", [f for f in faces if least <= f[1] < most]))
    rows += [(f"clip {c}", [f for f in faces if f[0] == c]) for c in sorted({f[0] for f in faces})]
    out = [(name, len(some), sum(f[2] for f in some)) for name, some in rows]
    print(f"Blur version {found['version']}, {len(marks)} pictures\n")
    print("| Faces | Marked | Still visible | Share | Between |\n|---|---|---|---|---|")
    for name, n, missed in out:
        low, high = between(missed, n)
        share = f"{100 * missed / n:.1f}%" if n else ""
        print(f"| {name} | {n} | {missed} | {share} | {low:.1f} to {high:.1f}% |")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    c = p.add_subparsers(dest="what", required=True)
    t = c.add_parser("take")
    t.add_argument("folder", type=Path)
    t.add_argument("clips", nargs="+")
    t.add_argument("--pictures", type=int, default=300)
    t.add_argument("--detector", default="weights/yunet.onnx")
    c.add_parser("count").add_argument("folder", type=Path)
    a = p.parse_args()
    if a.what == "take":
        take(a.folder, a.clips, a.pictures, a.detector)
    else:
        count(a.folder)
