# Run: python test_raytracer.py. The PNG is read back by Pillow, which is not our code.
import io
import math
import os
import random
import sys

import raytracer as rt


def main():
    # A ray down the -z axis at a unit sphere two units away enters at z=-1, so t is 1.
    sphere = rt.Sphere((0.0, 0.0, -2.0), 1.0, (1.0, 0.0, 0.0))
    assert abs(sphere.hit((0.0, 0.0, 0.0), (0.0, 0.0, -1.0)) - 1.0) < 1e-9
    # A ray that passes beside it, and one pointing the other way, must miss.
    assert sphere.hit((0.0, 1.5, 0.0), (0.0, 0.0, -1.0)) is None
    assert sphere.hit((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)) is None
    # Grazing the edge exactly touches it: the ray at y=1 meets the sphere at one point.
    assert abs(sphere.hit((0.0, 1.0, 0.0), (0.0, 0.0, -1.0)) - 2.0) < 1e-6
    # From inside, the hit is the exit point ahead, never the one behind.
    assert abs(sphere.hit((0.0, 0.0, -2.0), (0.0, 0.0, -1.0)) - 1.0) < 1e-9
    # The normal points outward.
    assert rt.dot(sphere.normal_at((0.0, 0.0, -1.0)), (0.0, 0.0, 1.0)) > 0.99

    # The floor's checker alternates every unit, in both directions.
    plane = rt.Plane(0.0, [(1.0, 1.0, 1.0), (0.0, 0.0, 0.0)])
    assert plane.colour_at((0.5, 0.0, 0.5)) != plane.colour_at((1.5, 0.0, 0.5))
    assert plane.colour_at((0.5, 0.0, 0.5)) != plane.colour_at((0.5, 0.0, 1.5))
    assert plane.colour_at((0.5, 0.0, 0.5)) == plane.colour_at((1.5, 0.0, 1.5))
    # A ray parallel to the floor never lands on it.
    assert plane.hit((0.0, 1.0, 0.0), (1.0, 0.0, 0.0)) is None

    # Shadows: the same patch of floor, with and without the sphere that blocks the
    # light. Comparing one point to itself keeps the checker's own colour out of it.
    down = (0.0, -1.0, 0.0)
    blocker = rt.SCENE[1]
    in_shadow = (0.65, 3.0, -3.23)  # where the light, through that sphere, meets the floor

    def floor_brightness(point):
        return sum(rt.shade(point, down)) / 3

    dark = floor_brightness(in_shadow)
    rt.SCENE.remove(blocker)
    bright = floor_brightness(in_shadow)
    rt.SCENE.insert(1, blocker)
    assert dark < bright * 0.6, f"the sphere casts no real shadow: {dark:.3f} vs {bright:.3f}"
    # And a point well clear of it must be unaffected by removing the sphere.
    clear = (-2.5, 3.0, -1.0)
    before = floor_brightness(clear)
    rt.SCENE.remove(blocker)
    assert abs(floor_brightness(clear) - before) < 0.02, "the sphere changes floor it does not touch"
    rt.SCENE.insert(1, blocker)

    # Nothing in the scene may come back as a negative or a NaN, which is what a
    # bad normal or a stray division produces and which the gamma step would hide.
    for x in (-2.0, -0.5, 0.0, 0.9, 2.2):
        for z in (-3.0, -2.0, -1.0):
            for channel in rt.shade((x, 3.0, z), down):
                assert channel == channel and channel >= 0.0, (x, z, channel)

    # Glass. Head on, a ray goes straight in; at 45 degrees the sine of its angle drops by 1.5.
    straight = rt.refract((0.0, 0.0, -1.0), (0.0, 0.0, 1.0), 1 / 1.5)
    assert max(abs(a - b) for a, b in zip(straight, (0.0, 0.0, -1.0))) < 1e-12, straight
    bent = rt.unit(rt.refract(rt.unit((1.0, 0.0, -1.0)), (0.0, 0.0, 1.0), 1 / 1.5))
    assert abs(bent[0] - math.sin(math.radians(45)) / 1.5) < 1e-12, bent
    # From inside, steeper than the critical angle of 41.8 degrees, all of it reflects.
    steep = (math.sin(math.radians(50)), 0.0, -math.cos(math.radians(50)))
    assert rt.refract(steep, (0.0, 0.0, 1.0), 1.5) is None
    assert [w for w, _, _ in rt.glass((0.0, 0.0, 0.0), steep, (0.0, 0.0, -1.0), 1.5)] == [1.0]
    # Schlick: 4% reflects head on, and nearly all of it at a grazing angle.
    head_on = rt.glass((0.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 0.0, 1.0), 1.5)
    assert abs(head_on[0][0] - 0.04) < 1e-12 and abs(head_on[0][0] + head_on[1][0] - 1) < 1e-12
    grazing = rt.glass((0.0, 0.0, 0.0), rt.unit((1.0, 0.0, -0.01)), (0.0, 0.0, 1.0), 1.5)
    assert grazing[0][0] > 0.9, grazing[0][0]
    # Leaving glass just under the critical angle, the light outside grazes the surface, so
    # most of it reflects: the share must climb toward all of it, not stay at 4%.
    leaving = (math.sin(math.radians(40)), 0.0, -math.cos(math.radians(40)))
    assert rt.glass((0.0, 0.0, 0.0), leaving, (0.0, 0.0, -1.0), 1.5)[0][0] > 0.2

    # Through a glass ball half a radius off centre: in at 30 degrees, bent to 19.47 inside,
    # out at 30 again, turned toward the axis by 2 * (30 - 19.47) degrees in all.
    ball = rt.Sphere((0.0, 0.0, -3.0), 1.0, rt.BLACK, ior=1.5)
    origin, way = (0.0, 0.5, 0.0), (0.0, 0.0, -1.0)
    for _ in range(2):
        point = rt.add(origin, rt.mul(way, ball.hit(origin, way)))
        normal = ball.normal_at(point)
        _, origin, way = rt.glass(point, way, normal, 1.5)[-1]
    turned = 2 * (math.radians(30) - math.asin(0.5 / 1.5))
    assert abs(math.asin(-way[1]) - turned) < 5e-3, math.degrees(math.asin(-way[1]))
    assert abs(math.degrees(math.acos(rt.dot(way, normal))) - 30) < 0.5

    # The ball in the scene: looking straight down onto it gives a real colour, and the
    # floor under it is shadowed, but less than under the solid red sphere.
    for channel in rt.shade((0.35, 3.0, -1.1), down):
        assert channel == channel and channel >= 0.0, channel
    under_glass = (0.633, -0.4, -1.267)  # just above where the light, through the ball, meets the floor
    shaded = floor_brightness(under_glass)
    ball = rt.SCENE.pop()
    unshaded = floor_brightness(under_glass)
    rt.SCENE.append(ball)
    assert 0.3 * unshaded < shaded < 0.95 * unshaded, (shaded, unshaded)
    # A solid ball further along the same line, between the glass and the light: the glass
    # no longer decides alone, and the floor is as dark as under any solid shadow.
    behind = rt.Sphere((-0.67, 1.11, -0.5), 0.2, (0.5, 0.5, 0.5))
    rt.SCENE.append(behind)
    both = floor_brightness(under_glass)
    rt.SCENE.remove(behind)
    assert both < 0.5 * shaded, (both, shaded)
    # Two glass balls in a row let through 0.6 of 0.6, not 0.6 once.
    second = rt.Sphere((-0.67, 1.11, -0.5), 0.2, rt.BLACK, ior=1.5)
    assert abs(rt.light_reaching((0.633, -0.5, -1.267), rt.unit(rt.sub(rt.LIGHT, (0.633, -0.5, -1.267)))) - 0.6) < 1e-9
    rt.SCENE.append(second)
    twice = rt.light_reaching((0.633, -0.5, -1.267), rt.unit(rt.sub(rt.LIGHT, (0.633, -0.5, -1.267))))
    rt.SCENE.remove(second)
    assert abs(twice - 0.36) < 1e-9, twice

    # Fresnel: the head-on share at a right angle, all of it at a grazing one, and more in between.
    assert rt.schlick(1.0, 0.25) == 0.25 and rt.schlick(0.0, 0.25) == 1.0
    assert rt.schlick(1.0, 0.25) < rt.schlick(0.7, 0.25) < rt.schlick(0.2, 0.25) < 1.0
    # One value worked by hand, so the formula is not only checked against itself: 0.04 + 0.96 * 0.5^5.
    assert abs(rt.schlick(0.5, 0.04) - 0.07) < 1e-12, rt.schlick(0.5, 0.04)
    # A black mirror sphere, lit from behind so it shows nothing of its own: hit dead centre, it is
    # exactly its head-on share of the sky straight behind the eye; hit at its rim, nearly all sky.
    real_scene, real_light = rt.SCENE[:], rt.LIGHT
    rt.SCENE[:] = [rt.Sphere((0.0, 0.0, -5.0), 1.0, rt.BLACK, reflect=0.5)]
    rt.LIGHT = (0.0, 0.0, -20.0)
    try:
        sky_behind = rt.shade((0.0, 0.0, 100.0), (0.0, 0.0, 1.0))  # nothing back there but sky
        centre = rt.shade((0.0, 0.0, 0.0), (0.0, 0.0, -1.0))
        assert all(abs(c - 0.5 * s) < 1e-9 for c, s in zip(centre, sky_behind)), (centre, sky_behind)
        # Near the rim the ray bounces off at a glancing angle, so the sky it shows is a different
        # part of the gradient: compare with the sky along the bounce itself.
        ray = rt.unit((0.0, 0.204, -1.0))  # the tangent is at 1 / sqrt(24), about 0.2041
        point = rt.mul(ray, rt.SCENE[0].hit((0.0, 0.0, 0.0), ray))
        normal = rt.SCENE[0].normal_at(point)
        bounce = rt.unit(rt.sub(ray, rt.mul(normal, 2 * rt.dot(ray, normal))))
        mirror = rt.SCENE.pop()
        sky_there = rt.shade((0.0, 0.0, 0.0), bounce)
        rt.SCENE.append(mirror)
        share = rt.schlick(-rt.dot(ray, normal), 0.5)
        rim = rt.shade((0.0, 0.0, 0.0), ray)
        assert share > 0.9, share
        assert all(abs(c - share * s) < 1e-9 for c, s in zip(rim, sky_there)), (rim, sky_there, share)
    finally:
        rt.SCENE[:], rt.LIGHT = real_scene, real_light

    # The PNG: render something tiny, then let Pillow tell us what we wrote.
    rows = rt.render(48, 27, samples=1, processes=1)
    data = rt.png(rows, 48, 27)
    assert data[:8] == b"\x89PNG\r\n\x1a\n"

    from PIL import Image  # noqa: E402

    image = Image.open(io.BytesIO(data))
    image.load()
    assert image.format == "PNG" and image.size == (48, 27) and image.mode == "RGB"
    for y in (0, 13, 26):
        for x in (0, 24, 47):
            expected = tuple(rows[y][x * 3:x * 3 + 3])
            assert image.getpixel((x, y)) == expected, f"pixel {x},{y}: {image.getpixel((x, y))} != {expected}"

    # The top row is sky and the bottom row is floor, so the picture is the right way up.
    sky = sum(rows[0][:9]) / 9
    floor = sum(rows[-1][:9]) / 9
    assert sky > 150 and abs(sky - floor) > 10, (sky, floor)

    print(f"ok ({image.size[0]}x{image.size[1]} read back by Pillow, {len(data)} bytes)")

    # Rows drawn by several processes, in whatever order they finish, must make exactly
    # the same file as one process drawing them top to bottom.
    alone = rt.png(rt.render(64, 36, samples=2, processes=1), 64, 36)
    shared = rt.png(rt.render(64, 36, samples=2, processes=3), 64, 36)
    assert shared == alone, "the parallel render differs from the single-process one"
    print("parallel render identical to the single-process one")

    # Depth of field. Every ray through one pixel starts somewhere on the lens and passes the
    # same point on the plane of focus, which is flat: 3 units ahead, not 3 units along the ray.
    eye, ahead, right, up = (0.0, 0.0, 0.0), (0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    slant = rt.unit((0.4, -0.3, -1.0))
    rng = random.Random(1)
    starts = []
    for _ in range(500):
        start, way = rt.lens_ray(eye, ahead, right, up, slant, 0.2, 3.0, rng)
        assert abs(start[2]) < 1e-12 and rt.length(start) <= 0.1 + 1e-12, f"{start} is off the lens"
        on_plane = rt.add(start, rt.mul(way, -3.0 / way[2]))
        assert rt.length(rt.sub(on_plane, rt.mul(slant, 3.0 / -slant[2]))) < 1e-9, "the rays miss the focal point"
        starts.append(start)
    # Uniform over the disc, a quarter of them land inside half the radius.
    inner = sum(rt.length(s) < 0.05 for s in starts) / len(starts)
    assert 0.18 < inner < 0.32, f"{inner:.2f} of the lens samples are inside half its radius"
    assert rt.lens_ray(eye, ahead, right, up, slant, 0.0, 3.0, rng) == (eye, slant), "no aperture must be a pinhole"

    # A pixel just past a ball's edge sees only sky when focused on the ball, and
    # partly the ball when focused far behind it: the edge is blurred.
    real_scene = list(rt.SCENE)
    try:
        rt.SCENE[:] = [rt.Sphere((0.0, 0.0, -4.0), 1.0, rt.BLACK)]
        edge = (math.sin(math.radians(15)), 0.0, -math.cos(math.radians(15)))  # the edge is at 14.48 degrees
        assert rt.nearest(eye, edge)[1] is None
        def ball_share(focus):
            rays = [rt.lens_ray(eye, ahead, right, up, edge, 0.2, focus, rng) for _ in range(400)]
            return sum(rt.nearest(*ray)[1] is not None for ray in rays) / len(rays)
        sharp, blurred = ball_share(3.75), ball_share(40.0)
        assert sharp == 0 and blurred > 0.1, (sharp, blurred)
    finally:
        rt.SCENE[:] = real_scene
    # The lens draws the same picture on any number of processes, and with no aperture
    # the picture is the pinhole one, byte for byte.
    lens = lambda processes: rt.render(48, 27, samples=2, processes=processes, aperture=0.15, focus=1.5)
    assert lens(1) == lens(3), "the lens render depends on how many processes drew it"
    assert rt.png(rt.render(64, 36, samples=2, processes=3, aperture=0.0), 64, 36) == alone
    print(f"depth of field: 500 rays meet at the focal point, an edge {blurred:.0%} blurred out of focus and sharp in it")

    # Triangles. A ray from the origin at (0.25, 0.25, -2) hits the triangle in the z=-2
    # plane at that point; one at (0.6, 0.6, -2) is past the long edge.
    tri = rt.Triangle((0.0, 0.0, -2.0), (1.0, 0.0, -2.0), (0.0, 1.0, -2.0), (1.0, 1.0, 1.0))
    to = rt.unit((0.25, 0.25, -2.0))
    assert abs(tri.hit((0.0, 0.0, 0.0), to) - rt.length((0.25, 0.25, -2.0))) < 1e-9
    assert tri.hit((0.0, 0.0, 0.0), rt.unit((0.6, 0.6, -2.0))) is None
    assert tri.hit((0.0, 0.0, 0.0), rt.unit((-0.1, 0.5, -2.0))) is None
    assert tri.hit((0.0, 0.0, 0.0), rt.unit((0.5, -0.1, -2.0))) is None
    # Behind the ray, side on, and seen from the back, which shadow rays need.
    assert tri.hit((0.0, 0.0, 0.0), rt.mul(to, -1)) is None
    assert tri.hit((0.0, 0.2, -2.0), (1.0, 0.0, 0.0)) is None
    assert abs(tri.hit((0.25, 0.25, -3.0), (0.0, 0.0, 1.0)) - 1.0) < 1e-9
    assert tri.normal_at(None) == (0.0, 0.0, 1.0)

    # Random rays against another method: meet the plane, then ask whether the point is on
    # the inner side of all three edges. Rays too close to an edge to call are skipped.
    rng = random.Random(7)

    def point():
        return tuple(rng.uniform(-2, 2) for _ in range(3))

    hits = compared = 0
    while compared < 3000:
        a, b, c, origin = point(), point(), point(), point()
        direction = rt.unit(rt.sub(rt.add(rt.mul(rt.add(a, b), 0.5), point()), origin))
        n = rt.cross(rt.sub(b, a), rt.sub(c, a))
        if abs(rt.dot(n, direction)) < 1e-3 * rt.length(n):
            continue
        t = rt.dot(n, rt.sub(a, origin)) / rt.dot(n, direction)
        p = rt.add(origin, rt.mul(direction, t))
        sides = [rt.dot(rt.cross(rt.sub(q, o), rt.sub(p, o)), n) / rt.length(n) / rt.length(rt.sub(q, o))
                 for o, q in ((a, b), (b, c), (c, a))]
        if min(abs(x) for x in sides) < 1e-6 or abs(t) < 1e-3:
            continue
        expected = t if t > 0 and min(sides) > 0 else None
        got = rt.Triangle(a, b, c, rt.BLACK).hit(origin, direction)
        assert (got is None) == (expected is None) and (got is None or abs(got - t) < 1e-6), (a, b, c, origin, direction, got, t)
        hits += expected is not None
        compared += 1
    assert hits > 300, hits

    # The pyramid's faces must point out, or its lit sides would shade as if facing away.
    faces = rt.pyramid((1.0, 0.0, -3.0), 0.5, 1.0, rt.BLACK)
    middle = (1.0, 0.25, -3.0)
    for face in faces:
        centroid = rt.add(face.a, rt.mul(rt.add(face.e1, face.e2), 1 / 3))
        assert rt.dot(face.normal, rt.sub(centroid, middle)) > 0, "a face of the pyramid points inward"
    # And the one in the scene casts a shadow, found the same way as the sphere's.
    green = [obj for obj in rt.SCENE if isinstance(obj, rt.Triangle)]
    behind = (-0.36, -0.4, -1.78)  # just outside the base and just above the floor, in its shadow
    dark = floor_brightness(behind)
    kept = list(rt.SCENE)
    rt.SCENE[:] = [obj for obj in kept if obj not in green]
    bright = floor_brightness(behind)
    rt.SCENE[:] = kept
    assert dark < bright * 0.6, f"the pyramid casts no real shadow: {dark:.3f} vs {bright:.3f}"
    print(f"triangles: {compared} random rays agree with a second method, {hits} of them hits")

    # A mesh's box tree must find the very triangle that testing every one of them finds.
    ring = rt.torus((0.0, 0.0, -2.0), 0.5, 0.18, rt.BLACK)
    hits = 0
    for _ in range(2000):
        origin = (rng.uniform(-2, 2), rng.uniform(-2, 2), rng.uniform(-0.5, 1))
        direction = rt.unit(rt.sub((rng.uniform(-0.8, 0.8), rng.uniform(-0.3, 0.3), rng.uniform(-2.8, -1.2)), origin))
        found = [(t, tri) for tri in ring.triangles if (t := tri.hit(origin, direction)) is not None]
        assert ring.closest(origin, direction) == min(found, default=(float("inf"), None), key=lambda f: f[0])
        hits += bool(found)
    assert hits > 1000, hits
    # Each face's winding agrees with the normals at its corners, and those blend across it:
    # a corner's own normal at the corner, their average in the middle.
    for tri in ring.triangles:
        assert all(rt.dot(tri.normal, n) > 0 for n in tri.normals), "a face of the ring is wound inward"
        b, c = rt.add(tri.a, tri.e1), rt.add(tri.a, tri.e2)
        for corner, n in zip((tri.a, b, c), tri.normals):
            assert max(abs(x - y) for x, y in zip(tri.normal_at(corner), n)) < 1e-9
        middle = rt.add(tri.a, rt.mul(rt.add(tri.e1, tri.e2), 1 / 3))
        expected = rt.unit(rt.add(rt.add(tri.normals[0], tri.normals[1]), tri.normals[2]))
        assert max(abs(x - y) for x, y in zip(tri.normal_at(middle), expected)) < 1e-9
    # In the scene, a ray that meets the ring is answered with one of its triangles.
    mesh = next(obj for obj in rt.SCENE if isinstance(obj, rt.Mesh))
    top = max(mesh.triangles, key=lambda tri: tri.a[1])  # on top of the tube, facing up
    down = rt.add(top.a, rt.add(rt.mul(rt.add(top.e1, top.e2), 1 / 3), (0.0, 0.05, 0.0)))
    assert rt.nearest(down, (0.0, -1.0, 0.0))[1] in mesh.triangles

    # OBJ: every way a face can name its corners, negative indices, a quad fanned into two.
    obj = """# a unit square and a triangle above it
v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
vn 0 0 2
vt 0.5 0.5
f 1 2 3 4
f -4/1/1 -3//1 -2/1/-1
f 1/1 2/1 4
"""
    square = rt.load_obj(obj, rt.BLACK)
    assert len(square.triangles) == 4
    corners = lambda tri: (tri.a, rt.add(tri.a, tri.e1), rt.add(tri.a, tri.e2))
    assert corners(square.triangles[1]) == ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)), "the quad was fanned wrongly"
    assert corners(square.triangles[2]) == ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0)), "negative indices count wrongly"
    assert square.triangles[2].normals == ((0.0, 0.0, 1.0),) * 3 and square.triangles[0].normals is None
    assert abs(square.closest((0.75, 0.25, 1.0), (0.0, 0.0, -1.0))[0] - 1.0) < 1e-9
    assert square.closest((1.5, 0.5, 1.0), (0.0, 0.0, -1.0))[1] is None
    scaled = rt.load_obj(obj, rt.BLACK, scale=2.0, offset=(0.0, 0.0, -5.0))
    assert abs(scaled.closest((1.5, 0.5, 0.0), (0.0, 0.0, -1.0))[0] - 5.0) < 1e-9
    for broken, why in (("v 0 0 0\nf 1 2 3", "line 2: f 1 2 3: index 2 names nothing"), ("v 0 0 0\nv 1 0 0\nf 1 2", "line 3"),
                        ("v 0 0 x", "line 1"), ("v 0 0 0", "no faces"), ("v 0 0 0\nf 1 0 1", "index 0 names nothing"),
                        ("v 0 0 0\nf 1 1 -2", "index -2 names nothing")):
        try:
            rt.load_obj(broken, rt.BLACK)
            raise AssertionError(f"{broken!r} was accepted")
        except ValueError as e:
            assert why in str(e), (broken, e)
    try:
        rt.load_obj("v 1 2\nv 0 1 0\nv 0 0 1\nf 1 2 3", rt.BLACK)
        raise AssertionError("a vertex of two numbers was accepted")
    except ValueError as e:
        assert "line 1" in str(e) and "three numbers" in str(e), e
    # Exporters leave in faces of no area and normals of no length; the first is dropped, the second unused.
    flat = rt.load_obj("v 0 0 0\nv 1 0 0\nv 2 0 0\nv 0 1 0\nvn 0 0 0\nf 1 2 3\nf 1//1 2//1 4//1", rt.BLACK)
    assert len(flat.triangles) == 1 and flat.triangles[0].normals is None
    # The OBJ format lets a backslash end a line that goes on in the next, as long faces are often written.
    one = rt.load_obj("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n", rt.BLACK)
    split = rt.load_obj("v 0 0 \\\n  0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 \\\n 3 \\\n 4\n", rt.BLACK)
    shape = lambda m: [(t.a, t.e1, t.e2) for t in m.triangles]
    assert len(split.triangles) == 2 and shape(split) == shape(one), "a backslash line was not joined"
    # A backslash inside a comment, as in a Windows path, ends nothing: the next line is still its own.
    tri = rt.load_obj("# exported from C:\\models\\\nv 0 0 0\nv 1 0 0 # corner \\\nv 0 1 0\nf 1 2 3\n", rt.BLACK)
    assert len(tri.triangles) == 1, "a comment ending in a backslash swallowed the next line"
    try:
        rt.load_obj("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 \\\n 9\n", rt.BLACK)
        raise AssertionError("a bad index on a joined line was accepted")
    except ValueError as e:
        assert "line 4" in str(e), e
    print(f"meshes: 2000 rays find the same triangle through the box tree as without it, {hits} hits; OBJ read")

    # A round lamp, radius 1, ten units straight up; a ball halfway, off to the side. From the
    # origin the ball hides part of the lamp's disc, so the share of rays that get through must be
    # one minus the overlap of two circles, by the formula, not by tracing anything.
    real = rt.SCENE[:], rt.LIGHT, rt.LIGHT_RADIUS, rt.SHADOW_RAYS, rt.rng
    try:
        rt.LIGHT, rt.LIGHT_RADIUS, rt.SHADOW_RAYS, rt.rng = (0.0, 10.0, 0.0), 1.0, 20000, random.Random(1)
        up = (0.0, 1.0, 0.0)

        def seen(offset, radius):
            rt.SCENE[:] = [rt.Sphere((offset, 5.0, 0.0), radius, rt.BLACK)]
            # The ball's shadow cone, cut by the lamp's plane: twice the offset out, this wide.
            c, rho = 2 * offset, 10.0 * math.tan(math.asin(radius / math.hypot(offset, 5.0)))
            R = 1.0
            if c >= R + rho: overlap = 0.0
            elif c <= abs(rho - R): overlap = math.pi * min(R, rho) ** 2
            else:
                overlap = (R * R * math.acos((c * c + R * R - rho * rho) / (2 * c * R))
                           + rho * rho * math.acos((c * c + rho * rho - R * R) / (2 * c * rho))
                           - 0.5 * math.sqrt((-c + R + rho) * (c + R - rho) * (c - R + rho) * (c + R + rho)))
            return rt.lamp_share((0.0, 0.0, 0.0), up), 1 - overlap / (math.pi * R * R)

        for offset, radius in ((0.4, 0.25), (0.3, 0.25), (0.55, 0.25), (0.2, 0.4)):
            got, want = seen(offset, radius)
            assert 0.05 < want < 0.95 and abs(got - want) < 0.02, (offset, radius, got, want)
        # A ball big enough to hide the whole lamp leaves no light at all, and a point lamp in
        # the first case sees straight past the ball, so its shadow there has no edge to blur.
        assert seen(0.0, 1.0)[0] == 0.0
        # Nothing in the way: every ray gets through, so exactly all of the lamp.
        rt.SCENE[:] = []
        assert rt.lamp_share((0.0, 0.0, 0.0), up) == 1.0
        # The same first ball and lamp turned 37 degrees about z: the disc must turn to face the point.
        w, side = (0.6, 0.8, 0.0), (0.0, 0.0, 1.0)
        rt.LIGHT = rt.mul(w, 10.0)
        rt.SCENE[:] = [rt.Sphere(rt.add(rt.mul(w, 5.0), rt.mul(side, 0.4)), 0.25, rt.BLACK)]
        tilted, want = rt.lamp_share((0.0, 0.0, 0.0), w), seen(0.4, 0.25)[1]
        assert abs(tilted - want) < 0.02, (tilted, want)
        rt.LIGHT, rt.LIGHT_RADIUS = (0.0, 10.0, 0.0), 0.0
        assert seen(0.4, 0.25)[0] == 1.0
    finally:
        rt.SCENE[:], rt.LIGHT, rt.LIGHT_RADIUS, rt.SHADOW_RAYS, rt.rng = real
    # The radius reaches the worker processes, and the random lamp points are drawn the same in each.
    soft = lambda processes: rt.png(rt.render(64, 36, samples=2, processes=processes, light_radius=0.4), 64, 36)
    one = soft(1)
    assert one == soft(3) and one != alone
    print("soft shadows: the lamp seen past a ball matches the overlap of two circles, four ways")

    # Tinted glass: from a ball's centre, level, the light crosses one radius to get out. Head on, 4% reflects
    # back in each time and leaves after two more radii, so Beer-Lambert keeps sum 0.04^k exp(-a(2k+1)r) of sum 0.04^k.
    kept = lambda a, r: sum(0.04 ** k * math.exp(-a * (2 * k + 1) * r) for k in range(4)) / sum(0.04 ** k for k in range(4))
    real = rt.SCENE[:], rt.LIGHT
    try:
        for radius in (0.5, 1.0, 2.0):
            rt.SCENE[:] = [rt.Sphere((0.0, 0.0, 0.0), radius, rt.BLACK, ior=1.5)]
            clear = rt.shade((0.0, 0.0, 0.0), (1.0, 0.0, 0.0))
            rt.SCENE[0].absorb = (1.0, 0.0, 0.25)
            tinted = rt.shade((0.0, 0.0, 0.0), (1.0, 0.0, 0.0))
            assert tinted[1] == clear[1], "a channel that absorbs nothing changed"
            for got, want in ((tinted[0] / clear[0], kept(1.0, radius)), (tinted[2] / clear[2], kept(0.25, radius))):
                assert abs(got - want) < 1e-4, (radius, got, want)
        # From outside, through the middle: 4% reflects off the front untinted, and the rest leaves
        # after crossing the width once, twice (back out the front), and so on, each width keeping T of the red.
        whole = lambda t: 0.04 + 0.96 * sum(0.04 ** k * 0.96 * t ** (k + 1) for k in range(4))
        # The lamp goes straight below, so neither face has a highlight, which is not light let through.
        rt.SCENE[:], rt.LIGHT = [rt.Sphere((0.0, 0.0, -3.0), 1.0, rt.BLACK, ior=1.5, absorb=(0.5, 0.0, 0.0))], (0.0, -100.0, -3.0)
        through = rt.shade((0.0, 0.0, 0.0), (0.0, 0.0, -1.0))
        rt.SCENE[0].absorb = None
        got = through[0] / rt.shade((0.0, 0.0, 0.0), (0.0, 0.0, -1.0))[0]
        # Within 5e-4: each ray starts 1e-3 off the surface, so it crosses a hair less glass.
        assert abs(got - whole(math.exp(-0.5 * 2.0)) / whole(1.0)) < 5e-4, got
    finally:
        rt.SCENE[:], rt.LIGHT = real
    # -g reaches the worker processes, and no tint leaves the picture as it was.
    tinted = lambda processes: rt.png(rt.render(48, 27, samples=1, processes=processes, tint=(0.0, 2.0, 2.0)), 48, 27)
    assert tinted(1) == tinted(3) != rt.png(rt.render(48, 27, samples=1, processes=1), 48, 27)
    assert rt.render(48, 27, samples=1, processes=1) == rt.render(48, 27, samples=1, processes=1, tint=(0.0, 0.0, 0.0))
    print("tinted glass: each channel fades as exp(-absorb * distance), through a radius or a whole ball")

    # -e moves the eye and reaches the workers; the default eye passed in leaves the picture as it was,
    # and the eye's own distance to the target is where a lens focuses by default.
    high = (0.0, 4.0, 2.0)
    moved = lambda processes: rt.png(rt.render(48, 27, samples=1, processes=processes, eye=high), 48, 27)
    assert moved(1) == moved(3) != rt.png(rt.render(48, 27, samples=1, processes=1), 48, 27)
    assert rt.render(48, 27, samples=1, processes=1, eye=rt.EYE) == rt.render(48, 27, samples=1, processes=1)
    lens = lambda **f: rt.render(32, 18, samples=1, processes=1, aperture=0.1, eye=high, **f)
    assert lens() == lens(focus=rt.length(rt.sub(rt.TARGET, high))) != lens(focus=rt.FOCUS)
    # From straight above, the camera's right is the floor's normal crossed with itself: no direction.
    for eye in (rt.TARGET, rt.add(rt.TARGET, (0.0, 3.0, 0.0)), rt.add(rt.TARGET, (0.0, -1e-3, 0.0))):
        try:
            rt.render(8, 4, samples=1, processes=1, eye=eye)
            raise AssertionError(f"the eye at {eye} was taken")
        except ValueError as e:
            assert "straight above" in str(e), e
    print("-e moves the eye, on any number of cores, and refuses one on or straight above the target")

    # -H sets the height on the command line; without it the picture stays 16:9. -a, -f, -l and -g are taken.
    import subprocess
    out = os.path.join(os.path.dirname(os.path.abspath(rt.__file__)), "t-size.png")
    pictures = {}
    try:
        for flags, size in ((["-w", "40", "-H", "30"], (40, 30)), (["-w", "32"], (32, 18)), (["-w", "32", "-a", "0.1", "-f", "2"], (32, 18)), (["-w", "32", "-l", "0.2"], (32, 18)), (["-w", "32", "-g", "0,1,1"], (32, 18)), (["-w", "32", "-e", "0,4,2"], (32, 18))):
            subprocess.run([sys.executable, rt.__file__, *flags, "-s", "1", "-p", "1", "-o", out], check=True, capture_output=True)
            got = Image.open(out)
            got.load()
            assert got.size == size, f"{flags} made {got.size}, not {size}"
            pictures[" ".join(flags)] = open(out, "rb").read()
        assert pictures["-w 32 -g 0,1,1"] != pictures["-w 32"], "-g left the glass clear"
        assert pictures["-w 32 -e 0,4,2"] != pictures["-w 32"], "-e left the eye where it was"
        for flags, words in ((["-e", "1,2"], "three numbers"), (["-e", "-0.1,3,-2.1"], "straight above"), (["-e", "0,inf,0"], "not nan or inf")):
            r = subprocess.run([sys.executable, rt.__file__, "-w", "8", "-s", "1", *flags, "-p", "1", "-o", out], capture_output=True, text=True)
            assert r.returncode == 1 and words in r.stderr and "Traceback" not in r.stderr, f"{flags}: {r.stderr[-200:]!r}"
        # A size or sample count that cannot make a picture is a one-line error, not a traceback or an empty PNG.
        for flags in (["-w", "8", "-s", "0"], ["-w", "0"], ["-w", "8", "-H", "0"], ["-w", "-5"], ["-w", "abc"], ["-p", "1", "-w"]):
            r = subprocess.run([sys.executable, rt.__file__, *flags, "-p", "1", "-o", out], capture_output=True, text=True)
            assert r.returncode != 0 and "Traceback" not in r.stderr and r.stderr.strip(), f"{flags}: {r.returncode} {r.stderr[-200:]!r}"
        # nan and inf pass every comparison; -a nan used to write a blank white picture.
        for flags in (["-a", "nan"], ["-f", "inf"], ["-l", "nan"], ["-g", "nan,0,0"]):
            r = subprocess.run([sys.executable, rt.__file__, "-w", "8", "-s", "1", *flags, "-p", "1", "-o", out], capture_output=True, text=True)
            assert r.returncode != 0 and "not nan or inf" in r.stderr, f"{flags}: {r.returncode} {r.stderr[-200:]!r}"
        # A flag that does not exist used to be ignored, and the full picture rendered without it.
        for flags in (["-x", "1"], ["--width", "9"], ["-w", "8", "-q"], ["-w", "8", "stray"]):
            r = subprocess.run([sys.executable, rt.__file__, "-s", "1", *flags, "-p", "1", "-o", out], capture_output=True, text=True, timeout=30)
            assert r.returncode == 1 and "not a flag" in r.stderr and "Traceback" not in r.stderr, f"{flags}: {r.returncode} {r.stderr[-200:]!r}"
        r = subprocess.run([sys.executable, rt.__file__, "--help"], capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.startswith("usage: python raytracer.py") and "-m model.obj" in r.stdout, r
        r = subprocess.run([sys.executable, rt.__file__, "-w", "8", "-s", "1", "-p", "1", "-o", out], capture_output=True, text=True)
        assert r.stdout.strip().endswith("1 sample per pixel"), r.stdout
        # An -o that cannot be written is refused at once; this render would take minutes.
        bad = os.path.join(os.path.dirname(out), "t-nodir", "x.png")
        r = subprocess.run([sys.executable, rt.__file__, "-w", "640", "-s", "4", "-p", "1", "-o", bad], capture_output=True, text=True, timeout=30)
        assert r.returncode != 0 and "Traceback" not in r.stderr and "x.png:" in r.stderr, f"{r.returncode} {r.stderr[-200:]!r}"
    finally:
        if os.path.exists(out):
            os.remove(out)
    print("-H sets the height, and 16:9 is the default")

    # -m puts an OBJ where the red ball was: longest side 1.6, centred on it, standing on the floor.
    import tempfile
    cube = os.path.join(tempfile.mkdtemp(), "cube.obj")
    with open(cube, "w") as f:
        f.write("v 0 0 0\nv 2 0 0\nv 2 1 0\nv 0 1 0\nv 0 0 3\nv 2 0 3\nv 2 1 3\nv 0 1 3\n"
                "f 4 3 2 1\nf 6 7 8 5\nf 2 6 5 1\nf 3 7 6 2\nf 4 8 7 3\nf 1 5 8 4\n")
    try:
        rt.use_model(cube)
        lo, hi = rt.Mesh.bounds(rt.SCENE[1].triangles)
        want_lo, want_hi = (-1.6 / 3, -0.5, -3.2), (1.6 / 3, -0.5 + 1.6 / 3, -1.6)
        assert all(abs(a - b) < 1e-9 for a, b in zip(lo + hi, want_lo + want_hi)), (lo, hi)
        rt.SCENE[1] = rt.BALL
        # A worker imports the file afresh, so 3 processes only match 1 if each loads the model itself.
        boxed = lambda processes: rt.render(48, 27, samples=1, processes=processes, model=cube)
        plain = rt.render(48, 27, samples=1, processes=1)
        assert boxed(1) == boxed(3) != plain
        rt.SCENE[1] = rt.BALL
        import subprocess
        r = subprocess.run([sys.executable, rt.__file__, "-m", cube + ".missing", "-o", cube + ".png"], capture_output=True, text=True)
        assert r.returncode == 1 and r.stderr.count("\n") == 1 and "Traceback" not in r.stderr, r
    finally:
        rt.SCENE[1] = rt.BALL
        os.remove(cube)
    print("-m stands an OBJ on the floor in the red ball's place, on any number of cores")


# Each worker process imports this file again, so nothing may run on import alone.
if __name__ == "__main__":
    main()
    sys.exit(0)
