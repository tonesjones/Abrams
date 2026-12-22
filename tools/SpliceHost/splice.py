"""Names and helpers for swapping meshes inside stock Abrams' compiled model."""

import copy

BODY_HOST_NAMES = {
    "abrams_model",
    "abrams_model_lod1",
    "abrams_model_lod2",
    "abrams_model_lod3",
}
FACE_HOST_NAMES = {
    "abrams_face_model",
    "abrams_face_model_lod1",
    "abrams_face_model_lod2",
    "abrams_face_model_lod3",
}


def norm_bone(name: str) -> str:
    if name.startswith("$cloth_"):
        return "cloth_" + name[7:]
    if name.startswith("_cloth_"):
        return "cloth_" + name[7:]
    return name


def apply_donor_layout(host_mesh: dict, donor_layout: dict) -> None:
    """Keep host name/index; replace buffer layout and MDAT pointer."""
    host_mesh["m_nDataBlock"] = donor_layout["m_nDataBlock"]
    host_mesh["m_vertexBuffers"] = copy.deepcopy(donor_layout["m_vertexBuffers"])
    host_mesh["m_indexBuffers"] = copy.deepcopy(donor_layout["m_indexBuffers"])
    host_mesh["m_toolsBuffers"] = copy.deepcopy(donor_layout.get("m_toolsBuffers", []))
    if "m_nMorphBlock" in donor_layout:
        host_mesh["m_nMorphBlock"] = donor_layout["m_nMorphBlock"]
    if "m_nVBIBBlock" in donor_layout:
        host_mesh["m_nVBIBBlock"] = donor_layout["m_nVBIBBlock"]
    if "m_nToolsVBBlock" in donor_layout:
        host_mesh["m_nToolsVBBlock"] = donor_layout["m_nToolsVBBlock"]
