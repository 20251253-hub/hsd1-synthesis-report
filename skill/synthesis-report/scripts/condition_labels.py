"""Human-readable labels for the verified central route's condition components."""
NAMES = {
    "CN(C)C=O": "DMF", "ClCCl": "디클로로메탄", "O=C(O)C(F)(F)F": "트리플루오로아세트산",
    "CN(C)C(On1nnc2cccnc21)=[N+](C)C.F[P-](F)(F)(F)(F)F": "HATU",
    "CCN(C(C)C)C(C)C": "DIPEA", "CCN=C=NCCCN(C)C": "EDC", "On1nnc2ccccc21": "HOBt",
}


def components(row):
    values = row["components"].split(" | ")
    if row["model"] == "Parrot":
        values = [value.split("=",1)[1] for value in values]
    return [NAMES.get(value,value) for value in values]
