"""Local engineering calculations. Units: mm, N, MPa. Never a print release gate.

No hidden bonding, hole filling, unit inference or calibrated material claims.
The small-strain solid model does not model bead voids, creep, contact or damage.
"""
from pathlib import Path
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import warnings
import zipfile
import xml.etree.ElementTree as ET
from importlib.metadata import version as package_version

import numpy as np
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import MatrixRankWarning, spsolve


VERSION = "0.1.0"


def acquire_worker(storage):
    """One solver/slicer across CLI and dashboard, including server restarts."""
    lock = (Path(storage) / ".worker.lock").open("a+b")
    try:
        lock.seek(0, 2)
        if lock.tell() == 0:
            lock.write(b"0"); lock.flush()
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock
    except OSError:
        lock.close()
        raise ValueError("Another engineering worker owns this storage; retry after it finishes")


def write_json(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def number(value, low, high, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return float(value)


def vector(value, name, limit=1e5):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{name} requires three numbers")
    return np.array([number(x, -limit, limit, name) for x in value])


def load_geometry(path, unit="mm"):
    if unit not in ("mm", "cm", "inch"):
        raise ValueError("Choose the file unit explicitly")
    # OBJ materials and file references are intentionally never loaded.
    with Path(path).open("rb") as f:
        mesh = trimesh.load(f, file_type=Path(path).suffix[1:], force="mesh", skip_materials=True, process=True)
    if not isinstance(mesh, trimesh.Trimesh) or not 4 <= len(mesh.faces) <= 400000:
        raise ValueError("A triangle mesh with 4–400,000 faces is required")
    if not np.isfinite(mesh.vertices).all():
        raise ValueError("Non-finite geometry")
    mesh.apply_scale({"mm": 1, "cm": 10, "inch": 25.4}[unit])
    if mesh.extents.max() > 2000 or mesh.extents.min() < 0.05:
        raise ValueError("Dimensions outside the local engineering envelope; check units")
    return mesh


def geometry_report(mesh):
    parts = sorted(mesh.split(only_watertight=False), key=lambda p: abs(p.volume), reverse=True)
    return {
        "units": "mm", "faces": len(mesh.faces), "bounds": mesh.bounds.tolist(),
        "dimensions": mesh.extents.tolist(), "watertight": bool(mesh.is_watertight),
        "components": [{"index": i, "faces": len(p.faces), "volumeMm3": abs(float(p.volume)),
                        "bounds": p.bounds.tolist(), "watertight": bool(p.is_watertight)} for i, p in enumerate(parts)],
    }


def union_solids(mesh):
    parts = list(mesh.split(only_watertight=False))
    if not all(p.is_volume for p in parts):
        raise ValueError("All shells must be closed, consistently oriented positive volumes; repair in CAD")
    if len(parts) > 100:
        raise ValueError("Too many separate solids; select a part in CAD first")
    return trimesh.boolean.union(parts, engine="manifold") if len(parts) > 1 else parts[0]


def regions(points, boxes):
    if not isinstance(boxes, list) or not 1 <= len(boxes) <= 12:
        raise ValueError("Specify 1–12 region boxes")
    result = np.zeros(len(points), dtype=bool)
    for box in boxes:
        lo = vector(box.get("min"), "region minimum")
        hi = vector(box.get("max"), "region maximum")
        if np.any(hi <= lo):
            raise ValueError("Region maximum must exceed minimum on all axes")
        result |= np.all((points >= lo) & (points <= hi), axis=1)
    return result


def load_scenarios(mass_kg, share, acceleration_g, lever_mm, cable_n):
    mass = number(mass_kg, 0.01, 100, "mass kg")
    share = number(share, 0.01, 1, "load share")
    g = number(acceleration_g, 1, 20, "acceleration multiplier")
    lever = number(lever_mm, 0, 2000, "lever mm")
    cable = number(cable_n, 0, 1000, "cable N")
    gravity = mass * 9.80665
    return [
        {"name": "Steady device weight", "forceN": gravity * share, "momentNmm": gravity * share * lever},
        {"name": "Handling / shock envelope", "forceN": gravity * share * g, "momentNmm": gravity * share * g * lever},
        {"name": "One bracket carrying the device", "forceN": gravity, "momentNmm": gravity * lever},
        {"name": "Cable pull at assumed lever", "forceN": cable, "momentNmm": cable * lever},
    ]


def tetrahedralize(mesh, size, output):
    import gmsh
    size = number(size, 0.4, 15, "mesh size mm")
    source = output / "selected.stl"
    mesh.export(source)
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 1)
        gmsh.merge(str(source))
        gmsh.model.mesh.classifySurfaces(math.radians(40), True, True, math.pi)
        gmsh.model.mesh.createGeometry()
        surfaces = [tag for dim, tag in gmsh.model.getEntities(2)]
        shell = gmsh.model.geo.addSurfaceLoop(surfaces)
        gmsh.model.geo.addVolume([shell])
        gmsh.model.geo.synchronize()
        gmsh.option.setNumber("Mesh.MeshSizeMin", size * 0.6)
        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 12)
        gmsh.option.setNumber("Mesh.ElementOrder", 1)
        gmsh.option.setNumber("Mesh.Algorithm3D", 1)
        gmsh.model.mesh.generate(3)
        tags, coords, _ = gmsh.model.mesh.getNodes()
        types, _, connectivity = gmsh.model.mesh.getElements(3)
        if any(t != 4 for t in types):
            raise ValueError("Expected linear tetrahedral elements")
        index = {int(tag): i for i, tag in enumerate(tags)}
        elements = np.array([[index[int(n)] for n in tet] for arr in connectivity for tet in arr.reshape(-1, 4)], dtype=int)
        if not 1 <= len(elements) <= 350000 or len(tags) > 90000:
            raise ValueError("Mesh exceeds local solve limits; use a coarser mesh or simplify CAD")
        gmsh.write(str(output / "volume.msh"))
        return np.asarray(coords).reshape(-1, 3), elements
    finally:
        gmsh.finalize()


def boundary_faces(tets):
    faces = np.concatenate([tets[:, [0, 1, 2]], tets[:, [0, 1, 3]], tets[:, [0, 2, 3]], tets[:, [1, 2, 3]]])
    faces = np.sort(faces, axis=1)
    unique, counts = np.unique(faces, axis=0, return_counts=True)
    return unique[counts == 1]


def elastic_solve(nodes, tets, config):
    """Constant-strain tetrahedra, engineering shear convention, isotropic solid."""
    E = number(config.get("elasticModulusMPa"), 10, 300000, "elastic modulus MPa")
    nu = number(config.get("poissonRatio"), 0.01, 0.45, "Poisson ratio")
    force = vector(config.get("forceN"), "force N")
    if np.linalg.norm(force) < 1e-8:
        raise ValueError("Specify a nonzero force")
    fixed = regions(nodes, config.get("fixedRegions"))
    fixed_nodes = nodes[fixed]
    if len(fixed_nodes) < 3 or np.linalg.matrix_rank(fixed_nodes - fixed_nodes.mean(axis=0), tol=1e-7) < 2:
        raise ValueError("Support region must contain at least three non-collinear mesh nodes")
    faces = boundary_faces(tets)
    tri = nodes[faces]
    selected_faces = regions(tri.mean(axis=1), config.get("loadRegions"))
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
    weights = np.zeros(len(nodes))
    np.add.at(weights, faces[selected_faces].ravel(), np.repeat(area[selected_faces] / 3, 3))
    if weights.sum() <= 1e-8:
        raise ValueError("Load region does not select any boundary-face centroids")
    if np.any(fixed & (weights > 0)):
        raise ValueError("Support and load selections overlap; separate the regions")
    F = (weights[:, None] / weights.sum() * force).ravel()
    coords = nodes[tets]
    A = np.concatenate([np.ones((*coords.shape[:2], 1)), coords], axis=2)
    volume = np.abs(np.linalg.det(A)) / 6
    if volume.min() < 1e-12:
        raise ValueError("Degenerate tetrahedra")
    edge_square_sum = sum(np.sum((coords[:, a] - coords[:, b])**2, axis=1) for a in range(4) for b in range(a+1,4))
    quality = 12 * (3 * volume)**(2/3) / edge_square_sum
    grad = np.linalg.inv(A)[:, 1:, :]
    B = np.zeros((len(tets), 6, 12))
    for a in range(4):
        dx, dy, dz = grad[:, :, a].T
        B[:, 0, 3*a] = dx
        B[:, 1, 3*a+1] = dy
        B[:, 2, 3*a+2] = dz
        B[:, 3, 3*a] = dy; B[:, 3, 3*a+1] = dx
        B[:, 4, 3*a+1] = dz; B[:, 4, 3*a+2] = dy
        B[:, 5, 3*a] = dz; B[:, 5, 3*a+2] = dx
    mu = E / (2 * (1 + nu)); lam = E * nu / ((1 + nu) * (1 - 2 * nu))
    C = np.zeros((6, 6)); C[:3, :3] = lam
    C[np.arange(3), np.arange(3)] += 2 * mu
    C[np.arange(3, 6), np.arange(3, 6)] = mu
    Klocal = np.einsum("eji,jk,ekl,e->eil", B, C, B, volume, optimize=True)
    dofs = (tets[:, :, None] * 3 + np.arange(3)).reshape(-1, 12)
    rows = np.repeat(dofs, 12, axis=1).ravel(); cols = np.tile(dofs, (1, 12)).ravel()
    K = coo_matrix((Klocal.ravel(), (rows, cols)), shape=(len(nodes)*3, len(nodes)*3)).tocsr()
    free = np.flatnonzero(~np.repeat(fixed, 3))
    if not len(free):
        raise ValueError("The entire model is constrained")
    u = np.zeros(len(nodes)*3)
    with warnings.catch_warnings():
        warnings.simplefilter("error", MatrixRankWarning)
        u[free] = spsolve(K[free][:, free], F[free])
    if not np.isfinite(u).all():
        raise ValueError("Singular or non-finite solve; inspect connected solids and supports")
    residual = K @ u - F
    relative = float(np.linalg.norm(residual[free]) / np.linalg.norm(F[free]))
    if relative > 1e-5:
        raise ValueError("Equilibrium residual too large; result rejected")
    stress6 = np.einsum("ij,ejk,ek->ei", C, B, u[dofs], optimize=True)
    stress = np.zeros((len(tets), 3, 3))
    stress[:, 0, 0], stress[:, 1, 1], stress[:, 2, 2] = stress6[:, :3].T
    stress[:, 0, 1] = stress[:, 1, 0] = stress6[:, 3]
    stress[:, 1, 2] = stress[:, 2, 1] = stress6[:, 4]
    stress[:, 0, 2] = stress[:, 2, 0] = stress6[:, 5]
    deviator = stress - np.trace(stress, axis1=1, axis2=2)[:, None, None] * np.eye(3) / 3
    vm = np.sqrt(1.5 * np.sum(deviator**2, axis=(1, 2)))
    disp = u.reshape(-1, 3)
    reaction = residual.reshape(-1, 3)[fixed].sum(axis=0)
    load_center = np.average(nodes, axis=0, weights=weights)
    support_center = fixed_nodes.mean(axis=0)
    moment = np.cross(load_center - support_center, force)
    # Average only for display; report raw element values independently.
    nodal_vm = np.zeros(len(nodes)); nodal_weight = np.zeros(len(nodes))
    np.add.at(nodal_vm, tets.ravel(), np.repeat(vm * volume, 4))
    np.add.at(nodal_weight, tets.ravel(), np.repeat(volume, 4))
    nodal_vm /= np.maximum(nodal_weight, 1e-30)
    summary = {
        "model": "linear isotropic solid; reference screening only", "nodes": len(nodes), "tetrahedra": len(tets),
        "meshQuality": {"minimumMeanRatio":float(quality.min()), "elementsBelowPointOne":int((quality < .1).sum()),
                        "tetrahedralVolumeMm3":float(volume.sum()), "convergence": "not established by a single solve"},
        "elasticModulusMPa": E, "poissonRatio": nu, "forceN": force.tolist(),
        "reactionN": reaction.tolist(), "forceBalanceN": (reaction + force).tolist(),
        "relativeFreeResidual": relative, "loadAreaMm2": float(area[selected_faces].sum()),
        "loadCentroidMm": load_center.tolist(), "supportCentroidMm": support_center.tolist(),
        "momentAboutSupportNmm": moment.tolist(), "fixedNodes": int(fixed.sum()),
        "maxDisplacementMm": float(np.linalg.norm(disp, axis=1).max()),
        "maxVonMisesMPa": float(vm.max()), "volumeWeightedP95VonMisesMPa": weighted_quantile(vm, volume, .95),
        "maxPrincipalTensionMPa": float(np.linalg.eigvalsh(stress)[:, -1].max()),
        "safetyFactor": None, "physicalAcceptance": "unverified",
        "limitations": ["Uncalibrated solid stiffness; infill and bead bonds are not represented",
                       "Sharp corners and fixed supports can produce singular stress peaks",
                       "Requires mesh refinement and boundary-condition sensitivity",
                       "No contact, fastener preload, creep, fatigue, buckling or temperature model"],
    }
    return summary, stress, volume, {"vertices": nodes.tolist(), "faces": faces.tolist(), "displacements": disp.tolist(),
                                     "stressMPa": nodal_vm.tolist(), "fixed": fixed.tolist(), "loaded": (weights > 0).tolist()}


def weighted_quantile(values, weights, fraction):
    order = np.argsort(values)
    return float(np.interp(fraction * weights.sum(), np.cumsum(weights[order]), values[order]))


def orientation_candidates(mesh, stresses=None, volumes=None):
    output = []
    directions = {"z+": [0,0,1], "z-": [0,0,-1], "x+": [1,0,0], "x-": [-1,0,0], "y+": [0,1,0], "y-": [0,-1,0]}
    for name, direction in directions.items():
        n = np.array(direction, dtype=float)
        transform = trimesh.geometry.align_vectors(n, [0,0,1])
        oriented = mesh.copy(); oriented.apply_transform(transform)
        z = oriented.triangles_center[:, 2] - oriented.bounds[0, 2]
        overhang = (oriented.face_normals[:, 2] < -math.cos(math.radians(45))) & (z > 0.25)
        item = {"id": name, "buildDirectionInModel": direction, "dimensionsMm": oriented.extents.tolist(),
                "fitsP1SWith5mmMargin": bool(np.all(oriented.extents <= 246)),
                "downwardSurfaceMm2": float(oriented.area_faces[overhang].sum()),
                "transform": transform.tolist(), "layerTensionP95MPa": None, "layerShearP95MPa": None}
        if stresses is not None:
            traction = stresses @ n
            normal = traction @ n
            shear = np.linalg.norm(traction - normal[:, None] * n, axis=1)
            item.update(layerTensionP95MPa=weighted_quantile(np.maximum(normal, 0), volumes, .95),
                        layerShearP95MPa=weighted_quantile(shear, volumes, .95))
        output.append(item)
    return output


def nonplanar_preview(mesh, config):
    """Surface-following XYZ research paths, never executable extrusion code."""
    candidate = next((c for c in orientation_candidates(mesh) if c["id"] == config.get("orientation", "z+")), None)
    if candidate is None:
        raise ValueError("Unknown orientation")
    oriented = mesh.copy(); oriented.apply_transform(candidate["transform"])
    oriented.apply_translation(-oriented.bounds[0])
    pitch = number(config.get("previewPitchMm", 3), 1, 10, "preview spacing mm")
    slope = math.tan(math.radians(number(config.get("previewSlopeDeg", 20), 1, 35, "preview slope degrees")))
    xs = np.arange(0, oriented.extents[0] + 0.01, pitch)
    ys = np.arange(0, oriented.extents[1] + 0.01, pitch)
    if len(xs) * len(ys) > 100000:
        raise ValueError("Too many preview samples")
    paths = []; rejected = 0
    for row, y in enumerate(ys):
        xline = xs if row % 2 == 0 else xs[::-1]
        origins = np.array([[x, y, oriented.bounds[1,2] + 1] for x in xline])
        locations, rays, _ = oriented.ray.intersects_location(origins, np.tile([0,0,-1.], (len(origins),1)), multiple_hits=True)
        top = {}
        for point, ray in zip(locations, rays):
            if int(ray) not in top or point[2] > top[int(ray)][2]:
                top[int(ray)] = point
        path = []
        for i in range(len(xline)):
            point = top.get(i)
            if point is not None:
                point = point + [0,0,.2]
            if point is None or (path and abs(point[2] - path[-1][2]) > pitch * slope):
                if len(path) > 1:
                    paths.append(np.array(path).tolist())
                path = []; rejected += 1
            if point is not None:
                path.append(point)
        if len(path) > 1:
            paths.append(np.array(path).tolist())
    segments = np.concatenate([np.diff(np.asarray(path), axis=0) for path in paths]) if paths else np.zeros((0,3))
    changing_z = int((np.abs(segments[:,2]) > 1e-5).sum())
    return {"paths": paths, "rejectedTransitions": rejected, "samplingPitchMm": pitch,
            "segmentsWithZChange":changing_z, "surfaceResult":"varying-Z samples" if changing_z else "planar-only surface samples",
            "geometry": {"vertices":oriented.vertices.tolist(), "faces":oriented.faces.tolist()},
            "orientation": candidate["id"], "executableGcode": False,
            "purpose": "Sparse surface-following XYZ visualization; not a complete layer or deposition plan",
            "unverified": ["Toolhead swept-volume collision", "Travel/retraction ordering", "Bead support between samples",
                           "Volumetric flow, adhesion and printer firmware limits"]}


def run_job(job):
    request = json.loads((job / "request.json").read_text())
    status = {"id": job.name, "state": "running", "startedAt": time.time(), "stage": "geometry", "engineVersion": VERSION}
    code_hash = digest(Path(__file__))
    worker_lock = None
    def stage(name):
        status["stage"] = name; write_json(job / "status.json", status)
        print(json.dumps({"event": "stage", "jobId": job.name, "stage": name}), flush=True)
    try:
        worker_lock = acquire_worker(job.parent)
        stage("geometry")
        source = job / ("source." + request.get("format", "stl"))
        mesh = load_geometry(source, request.get("unit", "mm"))
        original = geometry_report(mesh)
        mesh = union_solids(mesh)
        parts = sorted(mesh.split(), key=lambda p: abs(p.volume), reverse=True)
        component = request.get("component", 0)
        if type(component) is not int or not 0 <= component < len(parts):
            raise ValueError("Selected connected component does not exist")
        selected = parts[component]
        selected.export(job / "selected.stl")
        report = {"engineVersion": VERSION, "sourceSha256": digest(source), "original": original,
                  "engineSha256": code_hash, "dependencies": {p:package_version(p) for p in ("numpy","scipy","trimesh","gmsh","manifold3d")},
                  "afterExactUnion": geometry_report(mesh), "selectedComponent": component,
                  "assumptions": request.get("assumptions", "No context supplied"), "analysis": None, "slice": None,
                  "nonplanar": {"status": "research only", "executableGcode": False,
                                "requirements": ["Measured toolhead/nozzle collision envelope", "Machine XYZ motion and extrusion limits",
                                                 "Supported deposition surface and maximum slope", "Coupon adhesion and physical comparison"]}}
        write_json(job / "view.json", {"vertices": selected.vertices.tolist(), "faces": selected.faces.tolist()})
        if request.get("action") == "analyze":
            if request.get("boundaryReviewed") is not True:
                raise ValueError("Review support/load regions and assumptions before solving")
            stage("tetrahedral mesh")
            nodes, tets = tetrahedralize(selected, request.get("meshSizeMm", 3), job)
            stage("linear elastic solve")
            summary, stresses, volumes, view = elastic_solve(nodes, tets, request)
            summary["meshQuality"]["relativeVolumeDifference"] = abs(float(volumes.sum()) - selected.volume) / selected.volume
            report["analysis"] = summary
            report["orientations"] = orientation_candidates(selected, stresses, volumes)
            write_json(job / "view.json", view)
            np.savez_compressed(job / "fields.npz", nodes=nodes, tetrahedra=tets, stressMPa=stresses, volumeMm3=volumes)
        else:
            report["orientations"] = orientation_candidates(selected)
        if request.get("action") == "slice":
            raise ValueError("Slice the exported STL in your preferred slicer")
        if request.get("action") == "nonplanar":
            stage("nonplanar research preview")
            preview = nonplanar_preview(selected, request)
            write_json(job / "view.json", {**preview.pop("geometry"), "paths":preview["paths"]})
            write_json(job / "paths.json", preview)
            report["nonplanar"].update(pathCount=len(preview["paths"]), rejectedTransitions=preview["rejectedTransitions"],
                                       segmentsWithZChange=preview["segmentsWithZChange"],surfaceResult=preview["surfaceResult"])
        write_json(job / "report.json", report)
        status.update(state="complete", stage="complete", completedAt=time.time())
    except Exception as exc:
        status.update(state="failed", error=str(exc)[:500], errorClass=type(exc).__name__, completedAt=time.time())
        print(json.dumps({"event": "job_failed", "jobId": job.name, "errorClass": type(exc).__name__}), flush=True)
    write_json(job / "status.json", status)
    if worker_lock:
        worker_lock.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: engine.py JOB_DIRECTORY")
    run_job(Path(sys.argv[1]).resolve())
