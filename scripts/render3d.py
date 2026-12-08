"""3D scenes for Prism, built on the wrong-nebula engines through Sculta's official rigid-stack coordinator.

Sculta models the parts (.sculta), Hullyeah conditions them, BoneDry animates them (.bd, optional) and Jolteon
renders every frame. Prism then encodes, voices, captions and joins the clip like any other scene.
Engines are found in $STACK_REPOS (default ~/.prism/3d-engines), as built release binaries or on PATH.
"""
import os
import shutil
import sys
from pathlib import Path

REPOS = Path(os.environ.get("STACK_REPOS", Path(os.environ.get("PRISM_HOME", Path.home() / ".prism")) / "3d-engines"))
STACK = REPOS / "sculta" / "examples" / "rigid-stack"
ENGINES = {"sculta": "sculta-mcp", "hullyeah": "hullyeah-mcp", "bonedry": "bonedry", "jolteon": "jolteon-mcp"}
INSTALL = f"""3D scenes need the wrong-nebula engines in {REPOS} (or set STACK_REPOS):
  curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
  mkdir -p {REPOS} && cd {REPOS}
  for r in sculta hullyeah bonedry jolteon; do git clone --depth 1 https://github.com/wrong-nebula/$r; done
  for e in "sculta sculta-mcp" "hullyeah hullyeah-mcp" "bonedry bonedry" "jolteon jolteon-mcp"; do
    set -- $e; (cd $1 && nice cargo build --release -j 2 -p $2); done"""


def missing():
    """What is not installed, as a list of names (empty = ready)."""
    gone = [] if (STACK / "coordination.py").is_file() else ["sculta rigid-stack recipe"]
    for repo, binary in ENGINES.items():
        if not ((REPOS / repo / "target" / "release" / binary).is_file() or shutil.which(binary)):
            gone.append(binary)
    return gone


def ready_or_die(die):
    gone = missing()
    if gone:
        die(f"3D engines missing: {', '.join(gone)}\n{INSTALL}", 2)


def render(spec, root, frames_dir, w, h, fps, dur, note, pause):
    """Render a 3D scene to frames_dir/f-00000.png ... at w x h, one PNG per video frame.

    spec: {"3d": "x.sculta", "motion": "x.bd", "orbit": 360, "az": 30, "el": 22, "fov": 36, "fill": 0.62,
           "engine": "realtime"|"fast"|"pt", "lights": "<jolteon lighting lines>", "spp": 32}
    Frames already on disk are kept, so an interrupted render resumes. Returns the frame count."""
    os.environ["STACK_REPOS"] = str(REPOS)
    sys.path.insert(0, str(STACK))
    from coordination import Operations
    from rigid_glb import pose_code
    from stack import LIGHTS

    geometry = (root / spec["3d"]).read_text()
    motion = (root / spec["motion"]).read_text() if spec.get("motion") else None
    n = max(1, round(dur * fps))
    frames_dir.mkdir(parents=True, exist_ok=True)
    if all((p := frames_dir / f"f-{f:05d}.png").exists() and p.stat().st_size for f in range(n)):
        return n   # an earlier run finished every frame: no need to rebuild the asset
    work = frames_dir / "stack"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    op = Operations(work)
    try:
        # Hullyeah conditioning drops KHR_materials_transmission, so static glass renders the raw Sculta asset
        condition = spec.get("condition", motion is not None or "transmission" not in geometry)
        if motion and not condition:
            note("3d: animated scenes always pass through hullyeah (bonedry animates its output)")
        goals = ["animated"] if motion else ["visual"] if condition else ["cad"]
        chain = "sculta" + (" -> hullyeah" if goals != ["cad"] else "") + (" -> bonedry" if motion else "")
        note(f"3d: building {goals[0]} asset ({chain})")
        req = {"geometry": geometry, "goals": goals}
        if motion:
            req["motion"] = motion
        r = op.execute_request("achieve", req)
        asset = work / r["files"][goals[0]]
        tracks, children, times = op.clip if motion else (None, None, [0])
        j = op.client("jolteon")
        fov, fill = spec.get("fov", 36), spec.get("fill", 0.62)
        az0, el, orbit = spec.get("az", 30), spec.get("el", 22), spec.get("orbit", 360)
        engine = spec.get("engine", "realtime")
        extra = (f",spp={int(spec.get('spp', 32))},denoise=\"atrous\"" if engine == "pt" else "")
        j.call("tx", action="reset")
        setup = (f'import("{asset}",as="stack-visual")\ncamera(fov={fov}) | frame(fill={fill})\n'
                 f'{spec.get("lights", LIGHTS)}')
        strict = spec.get("strict", True)
        try:
            j.call("eval", code=setup, strict=strict)
        except Exception as e:
            if not strict:
                raise
            # strict also rejects intended looks (a liquid inside glass counts as an occluded hero): say so, go on
            note(f"3d: jolteon strict check failed, rendering without it:\n{str(e).strip()[-600:]}")
            strict = False
            j.call("tx", action="reset")
            j.call("eval", code=setup, strict=False)
        j.call("tx", action="checkpoint", tag="rest")
        for f in range(n):
            out = frames_dir / f"f-{f:05d}.png"
            if out.exists() and out.stat().st_size:
                continue
            if f % 30 == 0:
                pause()
                note(f"3d: frame {f + 1}/{n}")
            u = f / (n - 1) if n > 1 else 0.0
            j.call("tx", action="rollback", tag="rest")
            # the BoneDry clip is stretched over the scene (first to last pose); the camera orbits `orbit` degrees
            # around the subject, stepping f/n so a 360 loop doesn't show the same angle on its first and last frame
            pose = pose_code(tracks, children, round(u * (len(times) - 1))) + "\n" if motion else ""
            j.call("eval", code=f'camera(fov={fov}) | frame(fill={fill},az={az0 + orbit * f / n:.3f},el={el})\n{pose}'
                                f'render(engine="{engine}",res=({w},{h}),tone="agx"{extra})', strict=strict)
            tmp = out.with_suffix(".part.png")
            j.call("export", path=str(tmp))
            tmp.replace(out)
    finally:
        op.close()
        shutil.rmtree(work, ignore_errors=True)
    return n
