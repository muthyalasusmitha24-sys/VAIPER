"""Write the draft orthographic drawing and a headless view export."""
import argparse
import json
from pathlib import Path

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("decision", type=Path)
out = parser.parse_args().decision
c = json.loads((out/"candidate.json").read_text())
g = json.loads((ROOT/"demo.json").read_text(encoding="utf-8-sig"))
w, b, h, t = g["width_mm"], g["base_mm"], c["flange_mm"], c["thickness_mm"]
r, p, d, center = (g[k] for k in ("inside_radius_mm", "hole_pitch_mm", "hole_diameter_mm", "hole_height_mm"))
cols = [(w-p)/2, (w+p)/2]

pdf = Canvas(str(out/"M13_bracket_draft.pdf"), pagesize=landscape(A4))
pdf.setTitle("VAIPER seat bracket draft")
pdf.scale(mm, mm)
pdf.setLineWidth(.22)
pdf.rect(6,6,285,198)
pdf.setFont("Helvetica-Bold", 16/mm)
pdf.drawString(12,193,"VAIPER seat bracket | Draft engineering drawing")
pdf.setFont("Helvetica", 10/mm)
pdf.drawString(12,186,"DEMONSTRATOR - SYNTHETIC ASSUMPTIONS")
pdf.drawString(215,186,f"Variant {c['id']}  |  {c['profile']}")
entities = []


def line(x1,y1,x2,y2):
    pdf.line(x1,y1,x2,y2)
    entities.extend([(0,"LINE"),(8,"OUTLINE"),(10,x1),(20,y1),(11,x2),(21,y2)])


def rect(x,y,width,height):
    line(x,y,x+width,y)
    line(x+width,y,x+width,y+height)
    line(x+width,y+height,x,y+height)
    line(x,y+height,x,y)


def circle(x,y,radius):
    pdf.circle(x,y,radius)
    entities.extend([(0,"CIRCLE"),(8,"HOLES"),(10,x),(20,y),(40,radius)])


def text(x,y,label,size=9):
    pdf.setFont("Helvetica",size/mm)
    pdf.drawString(x,y,label)


# Orthographic view geometry uses the verified bracket dimensions, in mm.
for label, x, y, height, hole_y, leg in [
    ("FLOOR VIEW",23,108,b,center,"base"),
    ("SEAT-TRACK VIEW",23,40,h,center,"flange"),
]:
    rect(x,y,w,height)
    for col in cols:
        circle(x+col,y+hole_y,d/2)
    text(x,y-6,f"{label}   {w:g} wide x {height:g} {leg}")
    text(x,y-11,f"2x DIA {d:g}, pitch {p:g}, hole row {center:g} from virtual bend corner",8)

x,y=155,98
outer=r+t
line(x+outer,y,x+b,y)
line(x+b,y,x+b,y+t)
line(x+b,y+t,x+outer,y+t)
line(x,y+outer,x,y+h)
line(x,y+h,x+t,y+h)
line(x+t,y+h,x+t,y+outer)
for radius in (outer,r):
    cx,cy=x+outer,y+outer
    pdf.arc(cx-radius,cy-radius,cx+radius,cy+radius,180,90)
    entities.extend([(0,"ARC"),(8,"OUTLINE"),(10,cx),(20,cy),(40,radius),(50,180),(51,270)])
text(x,y-7,"END VIEW")
text(x,y-13,f"Thickness {t:g} mm | 90 deg bend | inside radius {r:g} mm")
text(x,y-19,"Datum proposal A: floor mounting plane",8)
text(x,y-24,"B: first floor hole axis | C: second floor hole clocking",8)
text(x,y-30,"Sample study only. Confirm datum targets, GD&T and shop capability.",8)
text(x,y-36,"Material: synthetic steel | Coating: to be specified",8)
text(x,y-42,"Proposed special characteristics: floor and track hole patterns",8)
pdf.line(6,27,291,27)
text(12,19,"VAIPER-SB-DEMO   |   Rev DRAFT   |   Sheet 1 of 1   |   Dimensions in mm")
text(12,12,"Separate M11 flat pattern for blank geometry. Drawing review pending.")
pdf.showPage()
pdf.save()
header=[(0,"SECTION"),(2,"HEADER"),(9,"$INSUNITS"),(70,4),
        (0,"ENDSEC"),(0,"SECTION"),(2,"ENTITIES")]
tail=[(0,"ENDSEC"),(0,"EOF")]
(out/"M13_bracket_views.dxf").write_text("".join(f"{key}\n{value}\n" for key,value in header+entities+tail))

