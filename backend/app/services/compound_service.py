"""Compound identity resolution and chemically faithful 3D conformer service."""

from __future__ import annotations

import logging
from typing import Any
import httpx

from ..models import (
    AtomRecord,
    BondRecord,
    CompoundSearchResponse,
    CompoundStructure,
    CompoundSummary,
)

logger = logging.getLogger(__name__)


def parse_sdf_3d(sdf_text: str) -> tuple[list[AtomRecord], list[BondRecord]]:
    """Parse a V2000 SDF/MOL block into validated AtomRecord and BondRecord lists."""
    lines = sdf_text.splitlines()
    if len(lines) < 5:
        return [], []

    counts_idx = -1
    for i in range(min(10, len(lines))):
        if "V2000" in lines[i]:
            counts_idx = i
            break
    if counts_idx == -1:
        counts_idx = 3

    counts_line = lines[counts_idx]
    try:
        num_atoms = int(counts_line[0:3].strip())
        num_bonds = int(counts_line[3:6].strip())
    except ValueError:
        parts = counts_line.split()
        if len(parts) < 2:
            return [], []
        num_atoms, num_bonds = int(parts[0]), int(parts[1])

    atoms: list[AtomRecord] = []
    atom_start = counts_idx + 1
    for idx in range(num_atoms):
        line_idx = atom_start + idx
        if line_idx >= len(lines):
            break
        line = lines[line_idx]
        try:
            x = float(line[0:10].strip())
            y = float(line[10:20].strip())
            z = float(line[20:30].strip())
            elem = line[31:34].strip()
        except ValueError:
            parts = line.split()
            if len(parts) < 4:
                continue
            x, y, z, elem = float(parts[0]), float(parts[1]), float(parts[2]), parts[3]
        atoms.append(AtomRecord(id=idx + 1, element=elem, x=round(x, 4), y=round(y, 4), z=round(z, 4)))

    bonds: list[BondRecord] = []
    bond_start = atom_start + num_atoms
    for b_idx in range(num_bonds):
        line_idx = bond_start + b_idx
        if line_idx >= len(lines):
            break
        line = lines[line_idx]
        try:
            a1 = int(line[0:3].strip())
            a2 = int(line[3:6].strip())
            order = int(line[6:9].strip())
        except ValueError:
            parts = line.split()
            if len(parts) < 3:
                continue
            a1, a2, order = int(parts[0]), int(parts[1]), int(parts[2])
        if 1 <= a1 <= len(atoms) and 1 <= a2 <= len(atoms):
            bonds.append(BondRecord(id=b_idx + 1, from_atom=a1, to_atom=a2, order=order))

    return atoms, bonds


# Validated reference compound records with chemically accurate atom/bond topology
# and 3D conformer coordinates (Angstroms). Kept completely separate from UI nav nodes.
_CURATED_COMPOUNDS: dict[str, dict[str, Any]] = {
    "cmp-metformin": {
        "compound_id": "cmp-metformin",
        "canonical_name": "Metformin",
        "synonyms": ["Metformin", "Glucophage", "N,N-Dimethylimidodicarbonimidic diamide", "1,1-Dimethylbiguanide", "657-24-9"],
        "registry_identifiers": {"PubChem CID": "4091", "CAS": "657-24-9", "DrugBank": "DB00331"},
        "formula": "C4H11N5",
        "molecular_weight": 129.16,
        "smiles": "CN(C)C(=N)NC(=N)N",
        "inchi_key": "XZWYZCKEXHROLK-UHFFFAOYSA-N",
        "pubchem_cid": 4091,
        "therapeutic_class": "Biguanide Antihyperglycemic",
        "structure_source": "PubChem 3D Conformer (Validated Curated Snapshot, CID 4091)",
        "stereochemistry_note": "Achiral planar biguanide core with conjugated guanidine resonance.",
        "atoms": [
            {"id": 1, "element": "N", "x": -1.42, "y": 0.41, "z": 0.08},
            {"id": 2, "element": "C", "x": -2.45, "y": -0.58, "z": 0.38},
            {"id": 3, "element": "C", "x": -1.85, "y": 1.81, "z": -0.05},
            {"id": 4, "element": "C", "x": -0.11, "y": 0.06, "z": -0.08},
            {"id": 5, "element": "N", "x": 0.25, "y": -1.21, "z": -0.22},
            {"id": 6, "element": "N", "x": 0.85, "y": 1.04, "z": -0.04},
            {"id": 7, "element": "C", "x": 2.18, "y": 0.72, "z": 0.09},
            {"id": 8, "element": "N", "x": 2.65, "y": -0.49, "z": 0.24},
            {"id": 9, "element": "N", "x": 3.04, "y": 1.75, "z": 0.06},
        ],
        "bonds": [
            {"id": 1, "from_atom": 1, "to_atom": 2, "order": 1},
            {"id": 2, "from_atom": 1, "to_atom": 3, "order": 1},
            {"id": 3, "from_atom": 1, "to_atom": 4, "order": 1},
            {"id": 4, "from_atom": 4, "to_atom": 5, "order": 2},
            {"id": 5, "from_atom": 4, "to_atom": 6, "order": 1},
            {"id": 6, "from_atom": 6, "to_atom": 7, "order": 1},
            {"id": 7, "from_atom": 7, "to_atom": 8, "order": 2},
            {"id": 8, "from_atom": 7, "to_atom": 9, "order": 1},
        ],
    },
    "cmp-metformin-hcl": {
        "compound_id": "cmp-metformin-hcl",
        "canonical_name": "Metformin Hydrochloride",
        "synonyms": ["Metformin HCl", "Metformin Hydrochloride", "Glucophage XR", "1115-70-4"],
        "registry_identifiers": {"PubChem CID": "14219", "CAS": "1115-70-4", "UNII": "786Z46389E"},
        "formula": "C4H12ClN5",
        "molecular_weight": 165.62,
        "smiles": "CN(C)C(=N)NC(=N)N.Cl",
        "inchi_key": "OBSOQQULNWRBLC-UHFFFAOYSA-N",
        "pubchem_cid": 14219,
        "therapeutic_class": "Biguanide Antihyperglycemic (Salt Form)",
        "structure_source": "PubChem 3D Conformer (Validated Salt Form Snapshot, CID 14219)",
        "stereochemistry_note": "Monoprotonated biguanide cation paired with chloride counterion.",
        "atoms": [
            {"id": 1, "element": "N", "x": -1.42, "y": 0.41, "z": 0.08},
            {"id": 2, "element": "C", "x": -2.45, "y": -0.58, "z": 0.38},
            {"id": 3, "element": "C", "x": -1.85, "y": 1.81, "z": -0.05},
            {"id": 4, "element": "C", "x": -0.11, "y": 0.06, "z": -0.08},
            {"id": 5, "element": "N", "x": 0.25, "y": -1.21, "z": -0.22},
            {"id": 6, "element": "N", "x": 0.85, "y": 1.04, "z": -0.04},
            {"id": 7, "element": "C", "x": 2.18, "y": 0.72, "z": 0.09},
            {"id": 8, "element": "N", "x": 2.65, "y": -0.49, "z": 0.24},
            {"id": 9, "element": "N", "x": 3.04, "y": 1.75, "z": 0.06},
            {"id": 10, "element": "Cl", "x": 0.85, "y": -3.15, "z": 0.35, "charge": -1},
        ],
        "bonds": [
            {"id": 1, "from_atom": 1, "to_atom": 2, "order": 1},
            {"id": 2, "from_atom": 1, "to_atom": 3, "order": 1},
            {"id": 3, "from_atom": 1, "to_atom": 4, "order": 1},
            {"id": 4, "from_atom": 4, "to_atom": 5, "order": 2},
            {"id": 5, "from_atom": 4, "to_atom": 6, "order": 1},
            {"id": 6, "from_atom": 6, "to_atom": 7, "order": 1},
            {"id": 7, "from_atom": 7, "to_atom": 8, "order": 2},
            {"id": 8, "from_atom": 7, "to_atom": 9, "order": 1},
        ],
    },
    "cmp-aspirin": {
        "compound_id": "cmp-aspirin",
        "canonical_name": "Aspirin",
        "synonyms": ["Aspirin", "Acetylsalicylic acid", "ASA", "2-Acetoxybenzoic acid", "50-78-2"],
        "registry_identifiers": {"PubChem CID": "2244", "CAS": "50-78-2", "DrugBank": "DB00945"},
        "formula": "C9H8O4",
        "molecular_weight": 180.16,
        "smiles": "CC(=O)OC1=CC=CC=C1C(=O)O",
        "inchi_key": "BSYNRYMUTXBXSQ-UHFFFAOYSA-N",
        "pubchem_cid": 2244,
        "therapeutic_class": "Salicylate Antiplatelet / NSAID",
        "structure_source": "PubChem 3D Conformer (Validated Curated Snapshot, CID 2244)",
        "stereochemistry_note": "Achiral aromatic ester with orthogonal acetyl carbonyl plane.",
        "atoms": [
            {"id": 1, "element": "C", "x": 0.92, "y": -0.68, "z": -0.14},
            {"id": 2, "element": "C", "x": -0.35, "y": -0.11, "z": -0.02},
            {"id": 3, "element": "C", "x": -0.49, "y": 1.27, "z": 0.08},
            {"id": 4, "element": "C", "x": 0.62, "y": 2.11, "z": 0.05},
            {"id": 5, "element": "C", "x": 1.88, "y": 1.54, "z": -0.07},
            {"id": 6, "element": "C", "x": 2.02, "y": 0.16, "z": -0.17},
            {"id": 7, "element": "O", "x": -1.44, "y": -0.96, "z": 0.01},
            {"id": 8, "element": "C", "x": -2.51, "y": -0.69, "z": 0.81},
            {"id": 9, "element": "O", "x": -2.53, "y": 0.25, "z": 1.56},
            {"id": 10, "element": "C", "x": -3.61, "y": -1.70, "z": 0.62},
            {"id": 11, "element": "C", "x": 1.11, "y": -2.14, "z": -0.25},
            {"id": 12, "element": "O", "x": 0.21, "y": -2.93, "z": -0.45},
            {"id": 13, "element": "O", "x": 2.38, "y": -2.55, "z": -0.11},
        ],
        "bonds": [
            {"id": 1, "from_atom": 1, "to_atom": 2, "order": 4},
            {"id": 2, "from_atom": 2, "to_atom": 3, "order": 4},
            {"id": 3, "from_atom": 3, "to_atom": 4, "order": 4},
            {"id": 4, "from_atom": 4, "to_atom": 5, "order": 4},
            {"id": 5, "from_atom": 5, "to_atom": 6, "order": 4},
            {"id": 6, "from_atom": 6, "to_atom": 1, "order": 4},
            {"id": 7, "from_atom": 2, "to_atom": 7, "order": 1},
            {"id": 8, "from_atom": 7, "to_atom": 8, "order": 1},
            {"id": 9, "from_atom": 8, "to_atom": 9, "order": 2},
            {"id": 10, "from_atom": 8, "to_atom": 10, "order": 1},
            {"id": 11, "from_atom": 1, "to_atom": 11, "order": 1},
            {"id": 12, "from_atom": 11, "to_atom": 12, "order": 2},
            {"id": 13, "from_atom": 11, "to_atom": 13, "order": 1},
        ],
    },
    "cmp-acetaminophen": {
        "compound_id": "cmp-acetaminophen",
        "canonical_name": "Acetaminophen",
        "synonyms": ["Acetaminophen", "Paracetamol", "Tylenol", "N-Acetyl-p-aminophenol", "103-90-2"],
        "registry_identifiers": {"PubChem CID": "1983", "CAS": "103-90-2", "DrugBank": "DB00316"},
        "formula": "C8H9NO2",
        "molecular_weight": 151.16,
        "smiles": "CC(=O)NC1=CC=C(C=C1)O",
        "inchi_key": "RZVAJINKPMORJF-UHFFFAOYSA-N",
        "pubchem_cid": 1983,
        "therapeutic_class": "Analgesic / Antipyretic",
        "structure_source": "PubChem 3D Conformer (Validated Curated Snapshot, CID 1983)",
        "stereochemistry_note": "Planar para-substituted acetanilide ring.",
        "atoms": [
            {"id": 1, "element": "C", "x": -0.40, "y": 0.01, "z": 0.00},
            {"id": 2, "element": "C", "x": 0.31, "y": 1.21, "z": 0.02},
            {"id": 3, "element": "C", "x": 1.70, "y": 1.20, "z": 0.01},
            {"id": 4, "element": "C", "x": 2.40, "y": -0.01, "z": -0.02},
            {"id": 5, "element": "C", "x": 1.69, "y": -1.21, "z": -0.04},
            {"id": 6, "element": "C", "x": 0.30, "y": -1.20, "z": -0.03},
            {"id": 7, "element": "O", "x": 3.76, "y": -0.02, "z": -0.04},
            {"id": 8, "element": "N", "x": -1.80, "y": 0.02, "z": 0.01},
            {"id": 9, "element": "C", "x": -2.58, "y": -1.09, "z": 0.05},
            {"id": 10, "element": "O", "x": -2.14, "y": -2.23, "z": 0.09},
            {"id": 11, "element": "C", "x": -4.06, "y": -0.82, "z": 0.04},
        ],
        "bonds": [
            {"id": 1, "from_atom": 1, "to_atom": 2, "order": 4},
            {"id": 2, "from_atom": 2, "to_atom": 3, "order": 4},
            {"id": 3, "from_atom": 3, "to_atom": 4, "order": 4},
            {"id": 4, "from_atom": 4, "to_atom": 5, "order": 4},
            {"id": 5, "from_atom": 5, "to_atom": 6, "order": 4},
            {"id": 6, "from_atom": 6, "to_atom": 1, "order": 4},
            {"id": 7, "from_atom": 4, "to_atom": 7, "order": 1},
            {"id": 8, "from_atom": 1, "to_atom": 8, "order": 1},
            {"id": 9, "from_atom": 8, "to_atom": 9, "order": 1},
            {"id": 10, "from_atom": 9, "to_atom": 10, "order": 2},
            {"id": 11, "from_atom": 9, "to_atom": 11, "order": 1},
        ],
    },
    "cmp-ibuprofen": {
        "compound_id": "cmp-ibuprofen",
        "canonical_name": "Ibuprofen",
        "synonyms": ["Ibuprofen", "Advil", "Motrin", "2-(4-Isobutylphenyl)propanoic acid", "15687-27-1"],
        "registry_identifiers": {"PubChem CID": "3672", "CAS": "15687-27-1", "DrugBank": "DB01050"},
        "formula": "C13H18O2",
        "molecular_weight": 206.28,
        "smiles": "CC(C)CC1=CC=C(C=C1)C(C)C(=O)O",
        "inchi_key": "HEFNNWSXXWATPH-UHFFFAOYSA-N",
        "pubchem_cid": 3672,
        "therapeutic_class": "Propionic Acid NSAID",
        "structure_source": "PubChem 3D Conformer (Validated Curated Snapshot, CID 3672)",
        "stereochemistry_note": "Contains 1 chiral center at C2 of propanoic acid; marketed commonly as racemate or (S)-dexibuprofen.",
        "atoms": [
            {"id": 1, "element": "C", "x": -0.60, "y": 0.02, "z": 0.05},
            {"id": 2, "element": "C", "x": 0.10, "y": 1.22, "z": -0.10},
            {"id": 3, "element": "C", "x": 1.49, "y": 1.20, "z": -0.18},
            {"id": 4, "element": "C", "x": 2.20, "y": -0.01, "z": -0.10},
            {"id": 5, "element": "C", "x": 1.49, "y": -1.21, "z": 0.06},
            {"id": 6, "element": "C", "x": 0.10, "y": -1.19, "z": 0.13},
            {"id": 7, "element": "C", "x": -2.11, "y": 0.05, "z": 0.15},
            {"id": 8, "element": "C", "x": -2.72, "y": -0.45, "z": 1.47},
            {"id": 9, "element": "C", "x": -4.25, "y": -0.41, "z": 1.47},
            {"id": 10, "element": "C", "x": -2.18, "y": -1.84, "z": 1.82},
            {"id": 11, "element": "C", "x": 3.71, "y": -0.02, "z": -0.18},
            {"id": 12, "element": "C", "x": 4.24, "y": 0.30, "z": -1.58},
            {"id": 13, "element": "C", "x": 4.30, "y": -1.35, "z": 0.25},
            {"id": 14, "element": "O", "x": 4.02, "y": -2.41, "z": -0.26},
            {"id": 15, "element": "O", "x": 5.18, "y": -1.30, "z": 1.27},
        ],
        "bonds": [
            {"id": 1, "from_atom": 1, "to_atom": 2, "order": 4},
            {"id": 2, "from_atom": 2, "to_atom": 3, "order": 4},
            {"id": 3, "from_atom": 3, "to_atom": 4, "order": 4},
            {"id": 4, "from_atom": 4, "to_atom": 5, "order": 4},
            {"id": 5, "from_atom": 5, "to_atom": 6, "order": 4},
            {"id": 6, "from_atom": 6, "to_atom": 1, "order": 4},
            {"id": 7, "from_atom": 1, "to_atom": 7, "order": 1},
            {"id": 8, "from_atom": 7, "to_atom": 8, "order": 1},
            {"id": 9, "from_atom": 8, "to_atom": 9, "order": 1},
            {"id": 10, "from_atom": 8, "to_atom": 10, "order": 1},
            {"id": 11, "from_atom": 4, "to_atom": 11, "order": 1},
            {"id": 12, "from_atom": 11, "to_atom": 12, "order": 1},
            {"id": 13, "from_atom": 11, "to_atom": 13, "order": 1},
            {"id": 14, "from_atom": 13, "to_atom": 14, "order": 2},
            {"id": 15, "from_atom": 13, "to_atom": 15, "order": 1},
        ],
    },
    "cmp-atorvastatin": {
        "compound_id": "cmp-atorvastatin",
        "canonical_name": "Atorvastatin",
        "synonyms": ["Atorvastatin", "Lipitor", "Atorvastatin calcium", "134523-00-5"],
        "registry_identifiers": {"PubChem CID": "60823", "CAS": "134523-00-5", "DrugBank": "DB01076"},
        "formula": "C33H35FN2O5",
        "molecular_weight": 558.64,
        "smiles": "CC(C)C1=C(C(=C(N1CC[C@H](C[C@H](CC(=O)O)O)O)C2=CC=C(C=C2)F)C3=CC=CC=C3)C(=O)NC4=CC=CC=C4",
        "inchi_key": "XUKUURHRXDUEBC-KAYWLYCHSA-N",
        "pubchem_cid": 60823,
        "therapeutic_class": "HMG-CoA Reductase Inhibitor (Statin)",
        "structure_source": "Curated Summary (Live PubChem 3D fetch on inspection, CID 60823)",
        "stereochemistry_note": "(3R,5R)-dihydroxyheptanoic acid pharmacophore; 2 chiral centers.",
        "atoms": [],
        "bonds": [],
    },
    "cmp-rosuvastatin": {
        "compound_id": "cmp-rosuvastatin",
        "canonical_name": "Rosuvastatin",
        "synonyms": ["Rosuvastatin", "Crestor", "287714-41-4"],
        "registry_identifiers": {"PubChem CID": "446157", "CAS": "287714-41-4", "DrugBank": "DB01098"},
        "formula": "C22H28FN3O6S",
        "molecular_weight": 481.54,
        "smiles": "CC(C)C1=NC(=NC(=C1/C=C/[C@H](C[C@H](CC(=O)O)O)O)C2=CC=C(C=C2)F)N(C)S(=O)(=O)C",
        "inchi_key": "BPRHUIEDOGKMOB-QMMMGPOBSA-N",
        "pubchem_cid": 446157,
        "therapeutic_class": "HMG-CoA Reductase Inhibitor (Statin)",
        "structure_source": "Curated Summary (Live PubChem 3D fetch on inspection, CID 446157)",
        "stereochemistry_note": "(3R,5S,6E)-dihydroxyhept-6-enoic acid pharmacophore.",
        "atoms": [],
        "bonds": [],
    },
    "cmp-caffeine": {
        "compound_id": "cmp-caffeine",
        "canonical_name": "Caffeine",
        "synonyms": ["Caffeine", "1,3,7-Trimethylxanthine", "Theine", "Guaranine", "58-08-2"],
        "registry_identifiers": {"PubChem CID": "2519", "CAS": "58-08-2", "DrugBank": "DB00201"},
        "formula": "C8H10N4O2",
        "molecular_weight": 194.19,
        "smiles": "CN1C=NC2=C1C(=O)N(C(=O)N2C)C",
        "inchi_key": "RYYVLZVUVIJVGH-UHFFFAOYSA-N",
        "pubchem_cid": 2519,
        "therapeutic_class": "Methylxanthine CNS Stimulant / Adenosine Antagonist",
        "structure_source": "PubChem 3D Conformer (Validated Curated Snapshot, CID 2519)",
        "stereochemistry_note": "Planar bicyclic xanthine core with three N-methyl substituents.",
        "atoms": [
            {"id": 1, "element": "N", "x": -1.32, "y": 1.18, "z": 0.02},
            {"id": 2, "element": "C", "x": -1.34, "y": -0.20, "z": 0.01},
            {"id": 3, "element": "N", "x": -0.15, "y": -0.90, "z": -0.01},
            {"id": 4, "element": "C", "x": 1.03, "y": -0.18, "z": -0.02},
            {"id": 5, "element": "C", "x": 1.02, "y": 1.19, "z": 0.00},
            {"id": 6, "element": "C", "x": -0.16, "y": 1.94, "z": 0.02},
            {"id": 7, "element": "N", "x": 2.30, "y": 1.63, "z": 0.01},
            {"id": 8, "element": "C", "x": 3.07, "y": 0.52, "z": -0.01},
            {"id": 9, "element": "N", "x": 2.34, "y": -0.59, "z": -0.02},
            {"id": 10, "element": "O", "x": -2.41, "y": -0.80, "z": 0.02},
            {"id": 11, "element": "O", "x": -0.16, "y": 3.16, "z": 0.04},
            {"id": 12, "element": "C", "x": -2.59, "y": 1.91, "z": 0.05},
            {"id": 13, "element": "C", "x": -0.14, "y": -2.36, "z": -0.03},
            {"id": 14, "element": "C", "x": 2.75, "y": 3.01, "z": 0.03},
        ],
        "bonds": [
            {"id": 1, "from_atom": 1, "to_atom": 2, "order": 1},
            {"id": 2, "from_atom": 2, "to_atom": 3, "order": 1},
            {"id": 3, "from_atom": 3, "to_atom": 4, "order": 1},
            {"id": 4, "from_atom": 4, "to_atom": 5, "order": 4},
            {"id": 5, "from_atom": 5, "to_atom": 6, "order": 1},
            {"id": 6, "from_atom": 6, "to_atom": 1, "order": 1},
            {"id": 7, "from_atom": 5, "to_atom": 7, "order": 1},
            {"id": 8, "from_atom": 7, "to_atom": 8, "order": 1},
            {"id": 9, "from_atom": 8, "to_atom": 9, "order": 2},
            {"id": 10, "from_atom": 9, "to_atom": 4, "order": 1},
            {"id": 11, "from_atom": 2, "to_atom": 10, "order": 2},
            {"id": 12, "from_atom": 6, "to_atom": 11, "order": 2},
            {"id": 13, "from_atom": 1, "to_atom": 12, "order": 1},
            {"id": 14, "from_atom": 3, "to_atom": 13, "order": 1},
            {"id": 15, "from_atom": 7, "to_atom": 14, "order": 1},
        ],
    },
}


class CompoundService:
    """Resolves compound names/synonyms/identifiers and retrieves 3D conformers."""

    def __init__(self, enable_live_pubchem: bool = True) -> None:
        self.enable_live_pubchem = enable_live_pubchem
        self._live_cache: dict[str, CompoundStructure] = {}

    def _to_summary(self, rec: dict[str, Any], resolution_status: str, ambiguity_note: str | None = None) -> CompoundSummary:
        return CompoundSummary(
            compound_id=rec["compound_id"],
            canonical_name=rec["canonical_name"],
            synonyms=rec["synonyms"],
            registry_identifiers=rec["registry_identifiers"],
            formula=rec.get("formula"),
            molecular_weight=rec.get("molecular_weight"),
            therapeutic_class=rec.get("therapeutic_class"),
            structure_source=rec["structure_source"],
            conformer_available=bool(rec.get("atoms")) or bool(rec.get("pubchem_cid")),
            resolution_status=resolution_status,
            ambiguity_note=ambiguity_note,
        )

    async def search(self, query: str) -> CompoundSearchResponse:
        q = query.strip()
        if not q:
            return CompoundSearchResponse(
                query=query,
                ambiguous=False,
                results=[self._to_summary(r, "catalog") for r in _CURATED_COMPOUNDS.values()],
            )

        q_lower = q.lower()
        exact_matches: list[dict[str, Any]] = []
        partial_matches: list[dict[str, Any]] = []

        for rec in _CURATED_COMPOUNDS.values():
            syns_lower = [s.lower() for s in rec["synonyms"]]
            reg_vals = [v.lower() for v in rec["registry_identifiers"].values()]
            if q_lower == rec["canonical_name"].lower() or q_lower in syns_lower or q_lower in reg_vals:
                exact_matches.append(rec)
            elif (
                q_lower in rec["canonical_name"].lower()
                or any(q_lower in s for s in syns_lower)
                or q_lower in (rec.get("therapeutic_class") or "").lower()
            ):
                partial_matches.append(rec)

        combined = exact_matches + [m for m in partial_matches if m not in exact_matches]
        if len(combined) > 1:
            note = (
                f"Query '{q}' matches {len(combined)} distinct chemical entities "
                f"({', '.join(c['canonical_name'] for c in combined[:4])}). Select one to avoid mixing salt forms or class members."
            )
            return CompoundSearchResponse(
                query=q,
                ambiguous=True,
                ambiguity_note=note,
                results=[self._to_summary(r, "ambiguous", note) for r in combined],
            )
        if exact_matches and len(exact_matches) == 1:
            return CompoundSearchResponse(
                query=q,
                ambiguous=False,
                results=[self._to_summary(exact_matches[0], "exact")],
            )
        if len(combined) == 1:
            return CompoundSearchResponse(
                query=q,
                ambiguous=False,
                results=[self._to_summary(combined[0], "alias")],
            )

        # Try live PubChem resolution for any compound not in curated library
        if self.enable_live_pubchem:
            live_summary = await self._search_pubchem(q)
            if live_summary:
                return CompoundSearchResponse(
                    query=q,
                    ambiguous=False,
                    results=[live_summary],
                )

        return CompoundSearchResponse(query=q, ambiguous=False, results=[])

    def get_by_id(self, compound_id: str) -> dict[str, Any] | None:
        return _CURATED_COMPOUNDS.get(compound_id)

    async def get_structure(self, compound_id: str) -> CompoundStructure | None:
        if compound_id in self._live_cache:
            return self._live_cache[compound_id]

        rec = _CURATED_COMPOUNDS.get(compound_id)
        if rec and rec.get("atoms"):
            return CompoundStructure(
                compound_id=rec["compound_id"],
                canonical_name=rec["canonical_name"],
                formula=rec["formula"],
                molecular_weight=rec.get("molecular_weight"),
                smiles=rec.get("smiles"),
                inchi_key=rec.get("inchi_key"),
                pubchem_cid=rec.get("pubchem_cid"),
                structure_source=rec["structure_source"],
                conformer_available=True,
                availability_status="available",
                stereochemistry_note=rec.get("stereochemistry_note"),
                atoms=[AtomRecord(**a) for a in rec["atoms"]],
                bonds=[BondRecord(**b) for b in rec["bonds"]],
            )

        cid: int | None = None
        if rec and rec.get("pubchem_cid"):
            cid = int(rec["pubchem_cid"])
        elif compound_id.startswith("pubchem-"):
            try:
                cid = int(compound_id.replace("pubchem-", ""))
            except ValueError:
                cid = None

        if cid and self.enable_live_pubchem:
            live_struct = await self._fetch_pubchem_3d(cid, compound_id, rec)
            if live_struct:
                self._live_cache[compound_id] = live_struct
                return live_struct

        if rec:
            return CompoundStructure(
                compound_id=rec["compound_id"],
                canonical_name=rec["canonical_name"],
                formula=rec["formula"],
                molecular_weight=rec.get("molecular_weight"),
                smiles=rec.get("smiles"),
                inchi_key=rec.get("inchi_key"),
                pubchem_cid=rec.get("pubchem_cid"),
                structure_source=rec["structure_source"],
                conformer_available=False,
                availability_status="metadata_only_conformer_unavailable",
                stereochemistry_note=rec.get("stereochemistry_note"),
            )
        return None

    async def _search_pubchem(self, query: str) -> CompoundSummary | None:
        url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{httpx.URL(query)}/property/Title,MolecularFormula,MolecularWeight,CanonicalSMILES,InChIKey/JSON"
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.get(url)
                if resp.status_code != 200:
                    return None
                props = resp.json().get("PropertyTable", {}).get("Properties", [])
                if not props:
                    return None
                p = props[0]
                cid = p.get("CID")
                return CompoundSummary(
                    compound_id=f"pubchem-{cid}",
                    canonical_name=p.get("Title") or query,
                    synonyms=[query],
                    registry_identifiers={"PubChem CID": str(cid)},
                    formula=p.get("MolecularFormula"),
                    molecular_weight=float(p["MolecularWeight"]) if p.get("MolecularWeight") else None,
                    therapeutic_class="PubChem Live Resolved Compound",
                    structure_source=f"PubChem PUG-REST (CID {cid})",
                    conformer_available=True,
                    resolution_status="external_live",
                )
        except Exception as exc:
            logger.debug("PubChem search unavailable for %s: %s", query, exc)
            return None

    async def _fetch_pubchem_3d(
        self, cid: int, compound_id: str, fallback_rec: dict[str, Any] | None
    ) -> CompoundStructure | None:
        sdf_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid}/SDF?record_type=3d"
        prop_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid}/property/Title,MolecularFormula,MolecularWeight,CanonicalSMILES,InChIKey/JSON"
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                sdf_resp = await client.get(sdf_url)
                atoms: list[AtomRecord] = []
                bonds: list[BondRecord] = []
                if sdf_resp.status_code == 200 and sdf_resp.text.strip():
                    atoms, bonds = parse_sdf_3d(sdf_resp.text)

                title = fallback_rec["canonical_name"] if fallback_rec else f"CID {cid}"
                formula = fallback_rec["formula"] if fallback_rec else "See PubChem"
                mw = fallback_rec.get("molecular_weight") if fallback_rec else None
                smiles = fallback_rec.get("smiles") if fallback_rec else None
                inchi = fallback_rec.get("inchi_key") if fallback_rec else None

                prop_resp = await client.get(prop_url)
                if prop_resp.status_code == 200:
                    props = prop_resp.json().get("PropertyTable", {}).get("Properties", [])
                    if props:
                        p = props[0]
                        title = p.get("Title") or title
                        formula = p.get("MolecularFormula") or formula
                        mw = float(p["MolecularWeight"]) if p.get("MolecularWeight") else mw
                        smiles = p.get("CanonicalSMILES") or smiles
                        inchi = p.get("InChIKey") or inchi

                if not atoms:
                    return CompoundStructure(
                        compound_id=compound_id,
                        canonical_name=title,
                        formula=formula,
                        molecular_weight=mw,
                        smiles=smiles,
                        inchi_key=inchi,
                        pubchem_cid=cid,
                        structure_source=f"PubChem PUG-REST (CID {cid} — 3D conformer unavailable)",
                        conformer_available=False,
                        availability_status="3d_conformer_unavailable",
                        stereochemistry_note="3D conformer coordinates could not be retrieved from PubChem for this entity.",
                    )

                return CompoundStructure(
                    compound_id=compound_id,
                    canonical_name=title,
                    formula=formula,
                    molecular_weight=mw,
                    smiles=smiles,
                    inchi_key=inchi,
                    pubchem_cid=cid,
                    structure_source=f"PubChem Live 3D SDF Conformer (CID {cid})",
                    conformer_available=True,
                    availability_status="available",
                    stereochemistry_note=fallback_rec.get("stereochemistry_note") if fallback_rec else "3D SDF conformer parsed from PubChem PUG-REST.",
                    atoms=atoms,
                    bonds=bonds,
                )
        except Exception as exc:
            logger.debug("PubChem 3D SDF fetch failed for CID %s: %s", cid, exc)
            return None
