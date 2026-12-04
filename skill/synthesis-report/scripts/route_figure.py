"""Draw the two verified forward reactions and mark their changing functional groups."""
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from rdkit import Chem
from rdkit.Chem.Draw import rdMolDraw2D

from prepare import ROOT, MAIN, read


def draw_molecule(smiles, smarts, rgb):
    mol = Chem.MolFromSmiles(smiles)
    matches = mol.GetSubstructMatches(Chem.MolFromSmarts(smarts))
    if len(matches) != 1:
        raise ValueError(f"Expected one reaction centre for {smarts}: {smiles}")
    atoms = list(matches[0])
    bonds = [b.GetIdx() for b in mol.GetBonds() if b.GetBeginAtomIdx() in atoms and b.GetEndAtomIdx() in atoms]
    drawer = rdMolDraw2D.MolDraw2DCairo(414, 228)
    drawer.drawOptions().padding = 0.09
    drawer.drawOptions().baseFontSize = 0.65
    drawer.DrawMolecule(mol, highlightAtoms=atoms, highlightBonds=bonds,
                        highlightAtomColors={a: rgb for a in atoms}, highlightBondColors={b: rgb for b in bonds})
    drawer.FinishDrawing()
    return Image.open(BytesIO(drawer.GetDrawingText())).convert("RGB")


def main():
    steps = [s for s in read(ROOT/"report/evidence.json")["selected_steps"] if s["id"] == MAIN]
    if [s["step"] for s in steps] != [1,2]:
        raise ValueError("Expected two verified steps for the central candidate")
    left, intermediate = steps[0]["smiles"].split(">>")
    protected, target = steps[1]["smiles"].split(">>")
    if Chem.MolToSmiles(Chem.MolFromSmiles(intermediate)) != Chem.MolToSmiles(Chem.MolFromSmiles(protected)):
        raise ValueError("Intermediate does not connect the two steps")
    reagents = left.split(".")
    acid_query = "[CX3](=[OX1])[OX2H1]"
    acid = next(s for s in reagents if Chem.MolFromSmiles(s).HasSubstructMatch(Chem.MolFromSmarts(acid_query)))
    amine, = [s for s in reagents if s != acid]
    warm, cool = (1.0,0.78,0.53), (0.57,0.85,0.78)
    rows = [
        ("1단계   아마이드 결합 형성", [(60,acid,acid_query,"카복실산"),(510,amine,"[NH1;R]","Boc 보호 고리 아민"),
            (1030,intermediate,"[N;R][CX3]=[OX1]","아마이드 중간체")], warm),
        ("2단계   고리 밖 아민의 Boc 보호기 제거", [
            (275,protected,"[NH1;!R]C(=O)OC([CH3])([CH3])[CH3]","보호된 아마이드 중간체"),
            (845,target,"[NH2;!R]","목표 물질 CHEMBL4909099")], cool),
    ]
    font_dir = Path(__file__).resolve().parents[1]/"assets/fonts"
    bold = ImageFont.truetype(str(font_dir/"NanumGothic-Bold.ttf"), 32)
    normal = ImageFont.truetype(str(font_dir/"NanumGothic-Regular.ttf"), 25)
    sheet = Image.new("RGB",(1480,680),"white")
    pen = ImageDraw.Draw(sheet)
    for index, (title, compounds, color) in enumerate(rows):
        y = 337 * index
        pen.text((24,y+10),title,font=bold,fill="#243e4c")
        for x,smiles,query,label in compounds:
            sheet.paste(draw_molecule(smiles,query,color), (x,y+55))
            pen.text((x+207,y+299),label,font=normal,anchor="mm",fill="#263d49")
        if index == 0:
            pen.text((490,y+158),"+",font=bold,anchor="mm",fill="#243e4c")
        start,end=(934,1018) if index == 0 else (713,822)
        pen.line((start,y+157,end,y+157),fill="#243e4c",width=5)
        pen.polygon([(end,y+147),(end+2,y+157),(end,y+167),(end+22,y+157)],fill="#243e4c")
    pen.line((24,332,1456,332),fill="#d5dfe2",width=2)
    folder = ROOT/"report/figures"
    folder.mkdir(parents=True,exist_ok=True)
    sheet.save(folder/"main_route.png")


if __name__=="__main__":
    main()
