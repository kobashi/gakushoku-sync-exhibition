"""Print at actual size. The quiet zone is part of the detector design."""
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
c=Canvas('lan-kit/head/marker-180mm.pdf',pagesize=A4,invariant=1)
c.setTitle('Aquarium | 180 mm calibration target')
c.setFont('Helvetica-Bold',14)
c.drawCentredString(105*mm,270*mm,'AQUARIUM    /    180 mm')
c.setFont('Helvetica',10)
c.drawCentredString(105*mm,261*mm,'A4   /   Print at 100%   /   No scaling')
for n,color in [(7,0),(5,1),(3,0)]:
    size=180*mm*n/7
    c.setFillGray(color)
    c.rect(105*mm-size/2,148.5*mm-size/2,size,size,stroke=0,fill=1)
c.line(55*mm,35*mm,155*mm,35*mm)
for x in [55,155]:
    c.line(x*mm,33*mm,x*mm,37*mm)
c.drawCentredString(105*mm,28*mm,'100 mm')
c.showPage()
c.save()
