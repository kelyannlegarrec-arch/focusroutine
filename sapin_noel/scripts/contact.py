"""Planche contact des aperçus : python3 contact.py OUT.png img1 img2 ..."""
import sys
from PIL import Image, ImageDraw
out, files = sys.argv[1], sys.argv[2:]
ims = [Image.open(f).convert('RGB') for f in files]
w, h = 270, 480
cols = min(len(ims), 6)
rows = (len(ims) + cols - 1) // cols
sheet = Image.new('RGB', (cols * w, rows * h), (20, 20, 20))
for i, (im, f) in enumerate(zip(ims, files)):
    im = im.resize((w, h))
    ImageDraw.Draw(im).text((6, 6), f.split('_')[-1].split('.')[0], fill=(255, 255, 0))
    sheet.paste(im, ((i % cols) * w, (i // cols) * h))
sheet.save(out)
