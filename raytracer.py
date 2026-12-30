# A ray tracer: spheres, triangles, glass, a checkered floor, shadows, reflections, writing its own PNG.
# Run: python raytracer.py [-o out.png] [-w 640] [-H 360] [-s 2] [-p processes] [-a aperture] [-f focus] [-l lamp radius] [-g R,G,B glass tint] [-m model.obj] [-e X,Y,Z eye]. DOCS.md explains the maths.
import math
import multiprocessing
import os
import random
import struct
import sys
import zlib

BLACK = (0.0, 0.0, 0.0)


def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def length(a): return math.sqrt(dot(a, a))


def unit(a):
    n = length(a)
    return (a[0] / n, a[1] / n, a[2] / n)


def refract(direction, normal, eta):
    # Snell's law, with the normal facing the incoming ray and eta = n1 / n2. None means
    # total internal reflection: the angle is too steep for any light to get out.
    cos_i = -dot(direction, normal)
    k = 1 - eta * eta * (1 - cos_i * cos_i)
    if k < 0:
        return None
    return add(mul(direction, eta), mul(normal, eta * cos_i - math.sqrt(k)))


def schlick(cos, r0):
    # Schlick's approximation: r0 of the light reflects head on, rising to all of it at a grazing angle.
    return r0 + (1 - r0) * (1 - cos) ** 5


def glass(point, direction, normal, ior):
    # The rays a glass surface sends on, each with its share of the light: a reflection,
    # and unless the angle is too steep, the rest bent through.
    entering = dot(direction, normal) < 0
    n = normal if entering else mul(normal, -1)
    bounce = unit(sub(direction, mul(n, 2 * dot(direction, n))))
    reflected = (add(point, mul(n, 1e-3)), bounce)
    bent = refract(direction, n, 1 / ior if entering else ior)
    if bent is None:
        return [(1.0, *reflected)]
    # Schlick's approximation of how much reflects, from the angle on the air side.
    cos = -dot(direction if entering else bent, n)
    r = schlick(cos, ((ior - 1) / (ior + 1)) ** 2)
    return [(r, *reflected), (1 - r, add(point, mul(n, -1e-3)), unit(bent))]


class Sphere:
    def __init__(self, centre, radius, colour, reflect=0.0, ior=None, absorb=None):
        self.centre, self.radius, self.colour, self.reflect = centre, radius, colour, reflect
        self.ior = ior  # index of refraction; set, the sphere is clear glass
        self.absorb = absorb  # glass only: how much red, green and blue it soaks up per unit crossed

    def hit(self, origin, direction):
        # |origin + t*direction - centre| = radius, solved as a quadratic in t.
        oc = sub(origin, self.centre)
        b = dot(oc, direction)
        c = dot(oc, oc) - self.radius * self.radius
        disc = b * b - c
        if disc < 0:
            return None
        root = math.sqrt(disc)
        for t in (-b - root, -b + root):
            if t > 1e-4:
                return t
        return None

    def normal_at(self, point):
        return unit(sub(point, self.centre))

    def colour_at(self, point):
        return self.colour


class Plane:
    ior = None

    def __init__(self, height, colours, reflect=0.0):
        self.height, self.colours, self.reflect = height, colours, reflect

    def hit(self, origin, direction):
        if abs(direction[1]) < 1e-6:
            return None
        t = (self.height - origin[1]) / direction[1]
        return t if t > 1e-4 else None

    def normal_at(self, point):
        return (0.0, 1.0, 0.0)

    def colour_at(self, point):
        # A checker is just the parity of the floored coordinates.
        odd = (math.floor(point[0]) + math.floor(point[2])) % 2
        return self.colours[odd]


class Triangle:
    ior = None

    def __init__(self, a, b, c, colour, reflect=0.0, normals=None):
        # The normal follows the winding: counter-clockwise seen from outside points out.
        # normals, one per corner, are blended across the face so a mesh looks smooth.
        self.a, self.e1, self.e2 = a, sub(b, a), sub(c, a)
        self.normal, self.colour, self.reflect = unit(cross(self.e1, self.e2)), colour, reflect
        self.normals = normals
        if normals:
            d00, d01, d11 = dot(self.e1, self.e1), dot(self.e1, self.e2), dot(self.e2, self.e2)
            self.bary = (d00, d01, d11, d00 * d11 - d01 * d01)

    def hit(self, origin, direction):
        # Moller-Trumbore: solve origin + t*direction = a + u*e1 + v*e2 by Cramer's rule,
        # and the point is inside when u, v and 1-u-v are all at least zero.
        p = cross(direction, self.e2)
        det = dot(self.e1, p)
        if abs(det) < 1e-12:
            return None
        s = sub(origin, self.a)
        u = dot(s, p) / det
        if u < 0 or u > 1:
            return None
        q = cross(s, self.e1)
        v = dot(direction, q) / det
        if v < 0 or u + v > 1:
            return None
        t = dot(self.e2, q) / det
        return t if t > 1e-4 else None

    def normal_at(self, point):
        if not self.normals:
            return self.normal
        # How far the point is towards b (u) and towards c (v), from the point's own position.
        d00, d01, d11, denom = self.bary
        w = sub(point, self.a)
        d20, d21 = dot(w, self.e1), dot(w, self.e2)
        u, v = (d11 * d20 - d01 * d21) / denom, (d00 * d21 - d01 * d20) / denom
        na, nb, nc = self.normals
        return unit(add(add(mul(na, 1 - u - v), mul(nb, u)), mul(nc, v)))

    def colour_at(self, point):
        return self.colour


class Mesh:
    # Many triangles behind one box tree (a BVH): a ray only tests the triangles in boxes it
    # passes through. DOCS.md has how it is built and what it saves.
    ior = None
    LEAF = 4

    def __init__(self, triangles):
        self.triangles = triangles
        self.root = self.build(triangles)

    @staticmethod
    def bounds(tris):
        pts = [p for t in tris for p in (t.a, add(t.a, t.e1), add(t.a, t.e2))]
        return tuple(min(p[i] for p in pts) for i in range(3)), tuple(max(p[i] for p in pts) for i in range(3))

    def build(self, tris):
        # Split at the median along the axis where the triangles' centres spread widest.
        lo, hi = self.bounds(tris)
        if len(tris) <= self.LEAF:
            return lo, hi, tris
        centre = lambda t, i: t.a[i] + (t.e1[i] + t.e2[i]) / 3
        axis = max(range(3), key=lambda i: max(centre(t, i) for t in tris) - min(centre(t, i) for t in tris))
        tris = sorted(tris, key=lambda t: centre(t, axis))
        half = len(tris) // 2
        return lo, hi, (self.build(tris[:half]), self.build(tris[half:]))

    def closest(self, origin, direction):
        # The nearest triangle hit and its distance. Boxes are tested by slabs: the ray is
        # inside the box between the last plane it enters and the first it leaves.
        inv = tuple(1 / d if d else float("inf") for d in direction)
        best_t, best = float("inf"), None
        stack = [self.root]
        while stack:
            lo, hi, kids = stack.pop()
            near, far = 0.0, best_t
            for i in range(3):
                t1, t2 = (lo[i] - origin[i]) * inv[i], (hi[i] - origin[i]) * inv[i]
                if t1 > t2:
                    t1, t2 = t2, t1
                near, far = max(near, t1), min(far, t2)
                if near > far:
                    break
            else:
                if isinstance(kids, tuple):
                    stack.extend(kids)
                    continue
                for tri in kids:
                    t = tri.hit(origin, direction)
                    if t is not None and t < best_t:
                        best_t, best = t, tri
        return best_t, best


def load_obj(text, colour, reflect=0.0, scale=1.0, offset=(0.0, 0.0, 0.0)):
    # Wavefront OBJ: v and vn lines, and f lines as i, i/j, i//k or i/j/k, counted from 1 or,
    # when negative, back from the latest. A face of more than three corners is fanned; a trailing backslash joins the next line.
    verts, norms, tris = [], [], []

    def pick(table, k):
        i = int(k)
        if not -len(table) <= i <= len(table) or i == 0:
            raise ValueError(f"index {i} names nothing: there are {len(table)}, counted from 1 or back from -1")
        return table[i - 1 if i > 0 else i]

    def three(words):
        if len(words) < 4:
            raise ValueError("a v or vn line needs three numbers")
        return tuple(float(w) for w in words[1:4])
    # A line ending in a backslash goes on in the next, unless the backslash is in a comment; it is reported under the line it began on.
    joined, held = [], None
    for number, raw in enumerate(text.splitlines(), 1):
        raw = raw.split("#")[0]
        if held:
            number, raw = held[0], held[1] + " " + raw
        held = (number, raw.rstrip()[:-1]) if raw.rstrip().endswith("\\") else None
        if not held:
            joined.append((number, raw))
    if held:
        joined.append(held)
    for number, line in joined:
        words = line.split("#")[0].split()
        if not words:
            continue
        try:
            if words[0] == "v":
                verts.append(add(mul(three(words), scale), offset))
            elif words[0] == "vn":
                # A normal of length 0 points nowhere, so a face using it is shaded flat instead.
                norms.append(unit(three(words)) if length(three(words)) else None)
            elif words[0] == "f":
                corners = []
                for w in words[1:]:
                    parts = w.split("/")
                    corners.append((pick(verts, parts[0]), pick(norms, parts[2]) if len(parts) > 2 and parts[2] else None))
                if len(corners) < 3:
                    raise ValueError("a face needs three corners")
                for i in range(1, len(corners) - 1):
                    (a, na), (b, nb), (c, nc) = corners[0], corners[i], corners[i + 1]
                    if length(cross(sub(b, a), sub(c, a))) == 0:
                        continue  # corners in a line: no area, so no ray can hit it
                    tris.append(Triangle(a, b, c, colour, reflect, (na, nb, nc) if na and nb and nc else None))
        except ValueError as e:
            raise ValueError(f"line {number}: {line.strip()}: {e}") from None
    if not tris:
        raise ValueError("no faces")
    return Mesh(tris)


def torus(centre, ring, tube, colour, reflect=0.0, around=32, across=16):
    # A ring lying flat: around the ring, then around the tube, each corner with its true normal.
    def at(i, j):
        a, b = 2 * math.pi * i / around, 2 * math.pi * j / across
        n = (math.cos(b) * math.cos(a), math.sin(b), math.cos(b) * math.sin(a))
        p = add(centre, ((ring + tube * math.cos(b)) * math.cos(a), tube * math.sin(b), (ring + tube * math.cos(b)) * math.sin(a)))
        return p, n
    tris = []
    for i in range(around):
        for j in range(across):
            (p00, n00), (p10, n10), (p01, n01), (p11, n11) = at(i, j), at(i + 1, j), at(i, j + 1), at(i + 1, j + 1)
            tris.append(Triangle(p00, p01, p10, colour, reflect, (n00, n01, n10)))
            tris.append(Triangle(p10, p01, p11, colour, reflect, (n10, n01, n11)))
    return Mesh(tris)


def pyramid(centre, half, height, colour, reflect=0.0):
    # Four sides on a square base; the base sits on the floor, so it is never seen.
    x, y, z = centre
    top = (x, y + height, z)
    corners = [(x - half, y, z + half), (x + half, y, z + half), (x + half, y, z - half), (x - half, y, z - half)]
    return [Triangle(corners[i], corners[(i + 1) % 4], top, colour, reflect) for i in range(4)]


SCENE = [
    Plane(-0.5, [(0.85, 0.85, 0.88), (0.18, 0.20, 0.24)], reflect=0.15),
    BALL := Sphere((0.0, 0.3, -2.4), 0.8, (0.85, 0.25, 0.25), reflect=0.35),
    Sphere((-1.35, -0.05, -1.9), 0.45, (0.25, 0.55, 0.85), reflect=0.1),
    Sphere((1.25, 0.0, -2.0), 0.5, (0.95, 0.80, 0.30), reflect=0.6),
    *pyramid((-0.62, -0.5, -1.5), 0.25, 0.55, (0.40, 0.75, 0.40), reflect=0.1),
    torus((-0.15, -0.42, -1.0), 0.18, 0.08, (0.70, 0.45, 0.85), reflect=0.2),
    GLASS := Sphere((0.35, -0.15, -1.1), 0.35, BLACK, ior=1.5),
]
LIGHT = (-2.2, 3.0, 0.4)
MODEL_SPOT, MODEL_SIZE = (0.0, -0.5, -2.4), 1.6


def use_model(path):
    # -m: an OBJ in the red ball's place, its longest side the ball's width, standing on the floor.
    text = open(path, encoding="utf-8", errors="replace").read()
    lo, hi = Mesh.bounds(load_obj(text, BLACK).triangles)
    k = MODEL_SIZE / max(h - l for l, h in zip(lo, hi))
    offset = (MODEL_SPOT[0] - k * (lo[0] + hi[0]) / 2, MODEL_SPOT[1] - k * lo[1], MODEL_SPOT[2] - k * (lo[2] + hi[2]) / 2)
    SCENE[1] = load_obj(text, BALL.colour, BALL.reflect, k, offset)
AMBIENT = 0.12
# -l: the lamp's radius. 0 is a point, with hard shadows; bigger blurs their edges, SHADOW_RAYS rays a point.
LIGHT_RADIUS, SHADOW_RAYS = 0.0, 16
rng = random.Random(0)  # render_row reseeds it per row, so the picture is the same on any number of cores


def nearest(origin, direction):
    best_t, best_obj = float("inf"), None
    for obj in SCENE:
        # A mesh answers with the triangle it hit, which is what knows its normal.
        t, obj = obj.closest(origin, direction) if isinstance(obj, Mesh) else (obj.hit(origin, direction), obj)
        if t is not None and t < best_t:
            best_t, best_obj = t, obj
    return best_t, best_obj


def light_reaching(point, to_light, light=None):
    # A shadow is the same question again: what is in the way to the light? Glass passes 60%
    # and the ray goes on past it, so a solid thing behind the glass still casts its shadow.
    left, through = length(sub(light or LIGHT, point)), 1.0
    for _ in range(16):
        t, blocker = nearest(point, to_light)
        if blocker is None or t >= left:
            return through
        if not blocker.ior:
            return 0.0
        hit = add(point, mul(to_light, t))
        # Each ball counts once, on the way in; leaving it costs nothing more.
        if dot(blocker.normal_at(hit), to_light) < 0:
            through *= 0.6
        point, left = add(hit, mul(to_light, 1e-3)), left - t - 1e-3
    return through


def lamp_share(point, to_light):
    # How much of the lamp the point sees. A round lamp looks like a disc from anywhere, so the
    # shadow rays go to random points on the disc facing the point. DOCS.md has the penumbra.
    if not LIGHT_RADIUS:
        return light_reaching(point, to_light)
    side = unit(cross(to_light, (0.0, 1.0, 0.0) if abs(to_light[1]) < 0.9 else (1.0, 0.0, 0.0)))
    other = cross(to_light, side)
    total = 0.0
    for _ in range(SHADOW_RAYS):
        r, a = LIGHT_RADIUS * math.sqrt(rng.random()), 2 * math.pi * rng.random()
        spot = add(LIGHT, add(mul(side, r * math.cos(a)), mul(other, r * math.sin(a))))
        total += light_reaching(point, unit(sub(spot, point)), spot)
    return total / SHADOW_RAYS


def shade(origin, direction, depth=0):
    t, obj = nearest(origin, direction)
    if obj is None:
        # Sky: a vertical gradient, so the reflections have something to show.
        k = 0.5 * (unit(direction)[1] + 1.0)
        return add(mul((1.0, 1.0, 1.0), 1 - k), mul((0.45, 0.62, 0.95), k))

    point = add(origin, mul(direction, t))
    normal = obj.normal_at(point)
    to_light = unit(sub(LIGHT, point))

    lit = max(0.0, dot(normal, to_light)) * lamp_share(add(point, mul(normal, 1e-3)), to_light)

    # Specular highlight: how closely the reflected light points back at us.
    highlight = BLACK
    if lit > 0:
        # Only where light lands: with the light straight behind, eye and light cancel and there is no halfway.
        half = unit(add(to_light, mul(direction, -1)))
        highlight = mul((1.0, 1.0, 1.0), 0.4 * max(0.0, dot(normal, half)) ** 48)

    if obj.ior:
        # Glass has no colour of its own: it is what it reflects plus what shows through it.
        colour = highlight
        if depth < 6:
            for weight, start, way in glass(point, direction, normal, obj.ior):
                colour = add(colour, mul(shade(start, way, depth + 1), weight))
        if obj.absorb and dot(direction, normal) > 0:
            # This ray crossed t of the glass to get out; Beer-Lambert keeps exp(-absorb * t) of each channel.
            colour = tuple(c * math.exp(-a * t) for c, a in zip(colour, obj.absorb))
        return colour

    colour = add(mul(obj.colour_at(point), AMBIENT + lit), highlight)

    if obj.reflect > 0 and depth < 4:
        bounce = sub(direction, mul(normal, 2 * dot(direction, normal)))
        reflected = shade(add(point, mul(normal, 1e-3)), unit(bounce), depth + 1)
        # reflect is the share head on; like any real surface, more reflects at a glancing angle.
        r = schlick(max(0.0, -dot(direction, normal)), obj.reflect)
        colour = add(mul(colour, 1 - r), mul(reflected, r))
    return colour


EYE, TARGET = (0.8, 0.75, 1.4), (-0.1, 0.1, -2.1)
FOCUS = length(sub(TARGET, EYE))  # sharp at the point looked at, in the red sphere, unless -f says otherwise


def camera(width, height, eye=EYE):
    # Off to one side, so the checker boundary at x=0 does not split the picture down the middle.
    # -e moves the eye; it still looks at TARGET, and must not be on it or straight above or below.
    side = cross(sub(TARGET, eye), (0.0, 1.0, 0.0))
    if length(side) < 1e-9 * max(1.0, length(sub(TARGET, eye))) ** 2:
        raise ValueError(f"the eye at {','.join(f'{c:g}' for c in eye)} is on or straight above or below the point looked at")
    forward = unit(sub(TARGET, eye))
    right = unit(side)
    up = cross(right, forward)
    half_w = math.tan(math.radians(55) / 2)
    return eye, forward, right, up, half_w, half_w * height / width


def lens_ray(eye, forward, right, up, direction, aperture, focus, rng):
    # A thin lens: start anywhere on a disc round the eye, aimed at where the pinhole ray meets
    # the plane of focus, so only things at that distance stay sharp. DOCS.md has the why.
    if not aperture:
        return eye, direction
    focal = add(eye, mul(direction, focus / dot(direction, forward)))
    r, a = aperture / 2 * math.sqrt(rng.random()), 2 * math.pi * rng.random()
    origin = add(eye, add(mul(right, r * math.cos(a)), mul(up, r * math.sin(a))))
    return origin, unit(sub(focal, origin))


def render_row(job):
    global rng, LIGHT_RADIUS
    y, width, height, samples, aperture, focus, LIGHT_RADIUS, GLASS.absorb, eye = job
    eye, forward, right, up, half_w, half_h = camera(width, height, eye)
    rng = random.Random(y)  # seeded by row, so any number of processes draws the same picture
    row = bytearray()
    for x in range(width):
        total = BLACK
        for sy in range(samples):
            for sx in range(samples):
                # Sample the pixel on a grid, which is what removes the jagged edges.
                u = (2 * ((x + (sx + 0.5) / samples) / width) - 1) * half_w
                v = (1 - 2 * ((y + (sy + 0.5) / samples) / height)) * half_h
                direction = unit(add(forward, add(mul(right, u), mul(up, v))))
                total = add(total, shade(*lens_ray(eye, forward, right, up, direction, aperture, focus, rng)))
        n = samples * samples
        for channel in mul(total, 1.0 / n):
            # sRGB gamma, without which everything looks too dark.
            row.append(min(255, max(0, round(255 * min(1.0, channel) ** (1 / 2.2)))))
    return bytes(row)


def render(width=480, height=270, samples=2, processes=None, aperture=0.0, focus=None, light_radius=0.0, tint=None, model=None, eye=EYE):
    # No pixel depends on another, so rows can be drawn in any order on any core. One
    # core is left free by default, so the machine stays usable while it renders.
    camera(width, height, eye)  # a bad eye is refused here, not once per row in every worker
    focus = length(sub(TARGET, eye)) if focus is None else focus
    jobs = [(y, width, height, samples, aperture, focus, light_radius, tint, eye) for y in range(height)]
    processes = processes or max(1, (os.cpu_count() or 2) - 1)
    if model:
        use_model(model)
    if processes == 1:
        return [render_row(job) for job in jobs]
    # A worker starts from a fresh import on Windows, so it loads the model itself.
    with multiprocessing.Pool(processes, use_model if model else None, (model,) if model else ()) as pool:
        return pool.map(render_row, jobs, chunksize=max(1, height // (processes * 8)))


def png(rows, width, height):
    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit, truecolour
    # Every scanline is prefixed with its filter type; 0 means the bytes are as they are.
    raw = b"".join(b"\0" + row for row in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    argv = sys.argv[1:]
    if argv[:1] in (["-h"], ["--help"]):
        print(open(__file__).read().split("\n")[1].replace("# Run: ", "usage: "))
        sys.exit(0)
    # Every flag takes one value, so a word in a flag's place that is not one is a typo, not something to ignore.
    for word in argv[::2]:
        if word not in ("-o", "-w", "-H", "-s", "-p", "-a", "-f", "-l", "-g", "-m", "-e"):
            sys.exit(f"{word}: not a flag; try --help for the list")

    def flag(name, kind, default):
        if name not in argv:
            return default
        try:
            return kind(argv[argv.index(name) + 1])
        except (IndexError, ValueError):
            sys.exit(f"{name} needs a value after it, as in the usage at the top of raytracer.py")
    out = flag("-o", str, "render.png")
    width = flag("-w", int, 480)
    samples = flag("-s", int, 2)
    processes = flag("-p", int, None)
    # -H sets the height; without it the picture is 16:9. The camera keeps its width and fits the height.
    height = flag("-H", int, round(width * 9 / 16))
    # -a is the lens's width in scene units (0, the default, is a pinhole); -f is how far ahead it is sharp.
    aperture = flag("-a", float, 0.0)
    focus = flag("-f", float, None)
    light_radius = flag("-l", float, 0.0)
    # -g R,G,B tints the glass ball: what it soaks up of each per unit crossed, so thick parts are deeper.
    tint = flag("-g", lambda v: tuple(float(x) for x in v.split(",")), None)
    model = flag("-m", str, None)
    eye = flag("-e", lambda v: tuple(float(x) for x in v.split(",")), EYE)
    # float() takes nan and inf, which pass every comparison below; -a nan made a blank white picture.
    if not all(math.isfinite(x) for x in (aperture, light_radius, focus or 1, *(tint or ()), *eye)):
        sys.exit("-a, -f, -l, -g and -e take ordinary numbers, not nan or inf")
    if len(eye) != 3:
        sys.exit("-e takes three numbers, as in -e 0,3,2")
    try:
        camera(1, 1, eye)
    except ValueError as e:
        sys.exit(f"-e: {e}")
    if tint and (len(tint) != 3 or min(tint) < 0):
        sys.exit("-g takes three numbers, 0 or more, as in -g 0,1.5,2")
    if aperture < 0 or light_radius < 0 or (focus is not None and focus <= 0):
        sys.exit("-a and -l must be 0 or more and -f more than 0")
    # A PNG cannot be 0 pixels on a side, and 0 samples would leave every pixel undefined.
    if min(width, height, samples) < 1 or (processes is not None and processes < 0):
        sys.exit("-w, -H and -s must be 1 or more, and -p 0 or more")
    if model:
        try:
            use_model(model)
        except (OSError, ValueError) as e:
            sys.exit(f"{model}: {e}")
    # Find out now if -o can be written, not after a render that may take minutes.
    existed = os.path.exists(out)
    try:
        open(out, "ab").close()
    except OSError as e:
        sys.exit(f"{out}: {e}")
    if not existed:
        os.remove(out)
    rows = render(width, height, samples, processes, aperture, focus, light_radius, tint, model, eye)
    try:
        open(out, "wb").write(png(rows, width, height))
    except OSError as e:
        sys.exit(f"{out}: {e}")
    print(f"{out}: {width}x{height}, {samples * samples} sample{'' if samples == 1 else 's'} per pixel")
