"""Draw the main candidate's two observed forward steps, in the order of the evidence."""
from rdkit.Chem import rdChemReactions
from rdkit.Chem.Draw import rdMolDraw2D
from PIL import Image, ImageDraw
from io import BytesIO
from prepare import ROOT, MAIN, read


def main():
    steps=[s for s in read(ROOT/"report/evidence.json")["selected_steps"] if s["id"]==MAIN]
    sheet=Image.new("RGB",(1200,280*len(steps)),"white")
    for n,step in enumerate(steps):
        rx=rdChemReactions.ReactionFromSmarts(step["smiles"],useSmiles=True)
        drawer=rdMolDraw2D.MolDraw2DCairo(1150,245)
        drawer.DrawReaction(rx)
        drawer.FinishDrawing()
        sheet.paste(Image.open(BytesIO(drawer.GetDrawingText())).convert("RGB"),(25,280*n+25))
        ImageDraw.Draw(sheet).text((16,280*n+7),f"Step {step['step']}",fill="#243746")
    folder=ROOT/"report/figures"
    folder.mkdir(parents=True,exist_ok=True)
    sheet.save(folder/"main_route.png")


if __name__=="__main__":
    main()
