# What I learned writing a ray tracer

## The light goes the wrong way on purpose

Physically, light leaves a lamp, bounces around and a little of it reaches the
eye. Simulating that means tracing billions of rays that never arrive. So a
ray tracer runs it backwards: one ray per pixel, out from the eye, and asks
what it meets. The lamp is only consulted once a surface is found, to ask
whether it can see the light. Everything else in the renderer is that same
question reused: a shadow is a ray from the surface to the lamp, a reflection
is a ray from the surface along the bounce, and both call the same routine
that made the first ray.

## The sphere is the easy shape, and that is why everyone uses it

A point is on the sphere when its distance from the centre is the radius.
Substituting the ray into that gives a quadratic in t, and the two roots are
where the ray enters and leaves. The near root is the visible surface, unless
it is behind you, in which case the far one is (which is what being inside the
sphere means). That is the whole intersection test, four lines, and it is why
every ray tracing tutorial starts with spheres rather than triangles.

## The two lines nobody mentions

**Epsilon.** A ray starting exactly on a surface immediately hits that same
surface at t near zero, so every surface shadows itself and the image turns
into grainy black noise. The fix is to start shadow and reflection rays a
thousandth of a unit along the normal, and to ignore hits closer than that.

**Gamma.** Screens are not linear: doubling the number in the file does not
double the light. The renderer's arithmetic is linear, so the result has to be
raised to the power 1/2.2 before it is written. Without it everything looks
dim and muddy, which is the single most common reason a first render looks
wrong when the maths is right.

## Antialiasing is just asking more than once

One ray per pixel gives a hard yes-or-no at every edge, so edges come out as
staircases. Sending a grid of rays through each pixel and averaging gives the
edge pixels a value in between, which is what the eye reads as a smooth line.
Three by three is nine times the work for a noticeably better picture, which
is the whole economy of rendering in one decision.

## Composition is a bug you can see

The first render put the camera on the axis at x=0, exactly where the
checkered floor changes square. The result had a seam straight down the
middle of the image, through the centre sphere, and it looked like a rendering
error. It was not: it was the geometry doing precisely what it was told. The
fix was to move the camera to one side, which is a reminder that in graphics,
"looks wrong" and "is wrong" are two different investigations.

## A PNG is simpler than it looks

Eight magic bytes, then chunks: each is a length, a four-letter tag, the
payload and a CRC32. The image chunk is the pixels zlib-compressed, with one
extra byte before every row saying which filter that row used. Zero means no
filter, which is legal and costs only a little size. Drop that byte and the
whole stream decodes shifted and every reader rejects it, which is exactly
what the test caught when I broke it on purpose.

## Testing a picture without looking at it

An image test that compares against a saved image only tells you something
changed, never whether it is right, and it fails the day you improve the
renderer. So these checks pin things that must be true regardless of how it
looks: a ray fired at a known sphere hits at a known distance, a grazing ray
touches at exactly one point, no channel is ever negative or NaN, and one
floor point gets darker when the sphere that blocks its light is put in the
scene and no darker when a distant sphere is removed. The PNG is then handed
to Pillow, because a file read back by my own reader would only prove my two
halves agree with each other.

## Using every core

No pixel depends on another, which makes a ray tracer the easiest kind of
program to spread across processors: hand out rows, collect them, write the
file. Threads would not help here, because Python runs one thread's bytecode at
a time; separate processes each get their own interpreter. The rows come back
through `Pool.map`, which returns results in the order they were asked for,
whatever order they finish in.

The full 640 by 360 image, nine samples a pixel:

| processes | time | speed-up |
| --- | --- | --- |
| 1 | 67.8s | 1x |
| 4 | 25.1s | 2.7x |
| 7 | 21.6s | 3.1x |

The machine reports eight processors, but Windows says four physical cores:
each runs two hardware threads, and a second thread on a core adds only about
15% to arithmetic like this. The default is every processor but one, so the
computer stays usable while it renders.

The check is the strictest one available: the image drawn by three processes
must be byte for byte the same file as the one drawn by one. Collecting rows in
the order they finish instead of the order they were asked for, the usual
mistake, fails it at once.

One Windows detail shaped the test file. A new process there starts by
importing the script that launched it, so a test file that ran its checks at
the top level would run them again in every worker, and its final `sys.exit`
would end the workers before they did anything. The checks now live in a
function that only runs when the file is the program being run.

## Glass is the same question asked twice more

A glass surface sends every ray on in two directions: some of it reflects, and
the rest bends through by Snell's law, n1 sin(a) = n2 sin(b). Both rays are
followed, and their colours are mixed by how much light each carries. Glass has
no colour of its own; it is only ever what it reflects plus what shows through.

The direction of travel matters in three places, and each was a bug the tests
caught when put back. On the way out the ratio of indices flips, 1.5 instead of
1/1.5. The surface normal must be turned to face the ray, or Snell's formula
bends the ray the wrong way. And going from glass to air past about 41.8
degrees, the formula asks for the square root of a negative number: no light
gets out at all, which is total internal reflection and the reason a glass ball
has a bright rim.

How much reflects comes from Schlick's approximation, 4% head on rising to all
of it at a grazing angle. The angle it wants is the one on the air side. Using
the angle inside the glass on the way out gives 4% just short of the critical
angle, so the light would drop from 96% transmitted to none in a single step.
The first version of the tests missed that and passed with it broken; a check
just under the critical angle now catches it.

The ball also turns the floor behind it upside down, as a real lens does, which
nobody wrote any code for.

The shadow was a shortcut at first: the shadow ray stopped at the first thing
in its way, and if that was glass it let 60% of the light through. A solid ball
behind the glass, between it and the lamp, would then cast no shadow at all.
Now the shadow ray goes on past glass, charging 60% once per ball, on the way
in, and stops at the first solid thing. Two glass balls in a row pass 36%. The
rendered scene came out pixel for pixel the same, since nothing in it sits
behind the glass, which is exactly why the shortcut had gone unnoticed; the
test adds a ball there to see it. What is still missing is caustics, the
bright spot real glass focuses onto the floor, which would mean following
light from the lamp rather than back from the eye.

## Every surface is a mirror at a glancing angle

The shiny spheres and the floor used to reflect a fixed share of the light,
whatever the angle. Real surfaces do not: look along a polished floor and it
mirrors the sky near the horizon, though straight down it barely reflects at
all. The glass already used Schlick's approximation for this, so it moved into
its own `schlick(cos, r0)` and every reflective surface uses it, with its
`reflect` value now meaning the share head on. The far floor fades into the
reflected sky and the spheres' edges turn to mirror, with no extra rays.

The test is a black mirror sphere in an empty sky, lit from behind so it shows
nothing of its own. Seen dead centre it must be exactly its head-on share of the
sky behind the eye; seen near its rim, exactly Schlick's share of the sky along
the bounce, over nine tenths. Both compare against `schlick` itself, which would
pass a wrong formula, so one value is also worked by hand: 0.04 + 0.96 x 0.5^5
is 0.07. Changing the fifth power to a fourth was caught only by that line.

Writing this test turned up a crash. With the light exactly opposite the eye,
the halfway vector for the highlight is zero, and normalising it divided by zero.
Since the glass change it had been worked out even where no light lands; it is
now computed only where it is used.


## Triangles, which is what everything else is made of

Spheres are easy, but almost every real model is a mesh of triangles. A
triangle is the points a + u*e1 + v*e2, where e1 and e2 are two of its edges,
and the point is inside when u, v and 1-u-v are all at least zero. Setting that
equal to the ray gives three equations in t, u and v. Moller and Trumbore's
trick is to solve them by Cramer's rule with two cross products, and to give up
as soon as u or v is out of range, before t is ever worked out. The plane the
triangle lies in is never computed at all.

The determinant is zero when the ray runs along the triangle's plane, so that
is a miss. Its sign says which side the ray came from. Renderers that only draw
closed meshes skip back faces by refusing a negative determinant, but here a
shadow ray from the floor meets the pyramid's faces from behind, so both signs
count. The normal comes from the winding: corners listed counter-clockwise, as
seen from outside, give a normal that points out.

The pyramid has four sides and no base, since the base sits on the floor and
nothing can see it. It made the render 1.68 times slower, timed with and
without it in turn in one process, because every ray now asks nine objects
instead of five, and the full picture went from 53 seconds to 87. A mesh of
thousands of triangles needs something better, which came next.

The checks work the hit out by hand for one triangle, and then compare 3,000
random rays at random triangles with a second method that meets the plane
first and then asks whether the point is on the inner side of all three edges.
Rays within a millionth of an edge are skipped, since the two methods may call
those either way. Ten breakages, and nine fail it. The tenth drops the u > 1
test, which is only an early exit: u + v > 1 rejects the same rays a step later.

The pyramid's shadow check was wrong at first. It looked straight down from
high above, like the sphere's, but that ray landed on the red sphere, and the
difference it measured was the pyramid's reflection in it. Turning off the
pyramid's shadow left the check passing. It now starts just above the floor.

## Meshes and the box tree

A ring made of 1,024 triangles, tested one by one, makes every ray ask 1,034
objects instead of ten. A small render of the scene took 26.4 seconds that
way against 0.28 without the ring. So a `Mesh` keeps its triangles in a tree
of boxes, a bounding volume hierarchy: the root box holds all of them, and
each box splits its triangles in two at the median of their centres, along
the axis where those centres spread widest, until four or fewer are left. A
ray tests a box by slabs: between each pair of parallel faces it is inside
for some stretch of t, and it is inside the box where all three stretches
overlap. Only boxes it enters are opened, and a box that starts further away
than the nearest hit so far is not opened at all. The same render took 0.40
seconds, 66 times faster than the loose triangles and the same picture to the
byte; the ring costs about what two spheres do. The full 640x360 render went
from 87 seconds to 112 on four cores, and is 318 on one, identical either way.

`nearest` asks a mesh for the triangle it hit, not just how far, since the
triangle is what knows the normal and the colour.

Flat triangles make a curved surface look cut from facets. So a triangle can
carry a normal at each corner, and the normal at a point is the three blended
by how near the point is to each corner, worked out from the point itself:
its barycentric weights. The ring gives each corner its true normal from the
torus, and an OBJ file gives them on `vn` lines. The shape is still the flat
triangles, so a shadow ray from near the edge of the lit side can meet the
triangle beside it; at 1,024 triangles that is not visible.

`load_obj` reads the parts of Wavefront OBJ that describe shape: `v` and `vn`
lines and `f` lines, with corners written as `i`, `i/j`, `i//k` or `i/j/k`,
counted from 1, or from the end when negative. A face of four or more corners
is fanned into triangles from its first corner. An index of 0 or past the end
is refused with its line, as is a face of fewer than three corners.

The checks: 2,000 random rays must find, through the tree, the very triangle
that testing all 1,024 finds; every face of the ring must be wound the way
its corner normals point; the blended normal must be each corner's own at the
corner and their average at the centre; a ray straight down onto the ring in
the scene must come back with one of its triangles; and OBJ text using every
corner form, negative indices and a quad must give triangles with exactly the
expected corners. Seven breakages fail it: slab ends not put in order, a box
that leaves out one corner of each triangle, the blend weights swapped, a
negative index one off, index 0 let through, a mesh answering as itself
rather than its triangle, and the ring wound inward. The first run missed
two of them, because the OBJ test only shot a ray at the square, and any
triangle in the same plane passes that; it now checks the corners. Changes
that only make the tree slower, such as splitting on the wrong axis, were not
counted, since every answer stays right.

## Depth of field is one more point on the ray

Until now every ray left from a single point, the eye, which is a pinhole
camera: everything is sharp at every distance. A real lens is a disc, and
only one distance is in focus. A thin lens is modelled with no glass at all.
Work out where the pinhole ray meets the plane of focus, start the ray at a
random point on the disc instead of the eye, and aim it at that same point.
Every ray through a pixel then meets at one point on that plane, so things
there stay sharp, and anything nearer or further is seen from a little
spread of places and blurs. The blur is the supersampling that was already
there: each of a pixel's samples gets its own spot on the lens.

The plane of focus is flat, at right angles to the view. Measuring the focus
distance along each ray instead would curve it into a bowl round the eye, and
the edges of a wall at the focus distance would blur. So the distance along
the ray is the focus divided by the cosine to the view direction.

The point on the disc is a radius times the square root of a random number.
Without the root the points crowd towards the centre, since there is as much
disc in the outer ring as in all of the middle; with it, a quarter of them
land inside half the radius, as area says they should.

Random numbers had to keep the parallel render byte for byte the same on any
number of processes. Each row gets its own generator seeded with its row
number, so a row draws the same lens points whichever process draws it and
whenever. With no lens, `-a` 0, the generator is never read and the picture
is the old one to the byte.

Out of focus the picture is grainy at a few samples a pixel, since nine
spots on a disc are not many; `-s 4` or more smooths it, at the usual cost.
The 320x180 preview with `-a 0.12 -f 2.4`, sharp at the glass ball, took 88
seconds at 16 samples a pixel on four cores. render.png is still the pinhole
picture.

The checks: 500 rays through one slanted pixel must all start on the lens
and pass one point on a flat plane of focus; a quarter of the lens points
must fall inside half the radius; a ray just past a ball's edge must miss it
from every point on the lens when focused on the ball, and hit it from a
fifth or more when focused far behind; and the lens picture must be the same
from one process and three. Five breakages, each failing a different check:
focus measured along the ray, the square root dropped, an unseeded
generator, the lens tilted out of its plane, and the rays left parallel
instead of turned to the focal point.

## A lamp with a size

A point lamp makes every shadow edge a hard line, which is the clearest sign
that a picture was traced. A real lamp has a size, so near a shadow's edge a
point on the floor sees part of the lamp and not the rest. That band is the
penumbra, and the fully dark middle is the umbra.

`-l` gives the lamp a radius. Instead of one shadow ray to the lamp's centre,
each lit point sends 16 to random spots on it and counts the share that get
through. A ball looks like a disc from every side, so the spots are drawn on
the disc that faces the point, at right angles to the line to the centre,
with the same square root as the lens uses to spread them evenly. Each ray is
followed only as far as its own spot, not the centre, and glass still passes
60% of whatever goes through it. Lambert's cosine and the highlight still use
the centre: that is the part a small lamp barely changes.

The random spots come from the same per-row generator as the lens, so the
picture is the same on any number of cores. The radius has to travel inside
each row's job, because a worker process on Windows starts fresh and never
sees a global the main process set. With `-l` 0 the generator is not touched
for shadows, and both the default picture and the lens picture come out
identical to the byte to what they were before.

Sixteen rays is not many, so the penumbra is grainy at low `-s`. Every one
of a pixel's samples draws its own 16, which is what smooths it, at sixteen
times the cost of the shadow rays.

The check needs no picture. A lamp of radius 1 ten units straight up, and a
ball halfway, off to one side: from the origin the ball's shadow cone cuts the
lamp's plane in a circle, so the share of the lamp that is visible is one
minus the overlap of two circles, which has a closed formula. With 20,000
rays the traced share must land within 0.02 of it, for four balls. A ball big
enough to hide the whole lamp must give exactly 0, an empty scene exactly 1,
and the point lamp must see straight past the first ball. The first case is
then turned 37 degrees and must give the same share, and the soft render must
be the same from one process and from three.

Seven breakages; six fail the check. The first version of the check missed two of
them. Dividing by one ray too many moves the answer by 1 in 20,000, so only the
empty scene's exact 1 catches it. A disc left lying flat instead of facing the
point looks identical from straight below, so the lamp had to be tilted to
catch that. The one still missed measures each shadow ray only as far as the
lamp's centre instead of its own spot on the disc. That differs only for
something inside the lamp itself, and the scene puts nothing there.

## Coloured glass gets deeper where it is thicker

Clear glass bends light but keeps all of it. Coloured glass also soaks some up,
and the further light travels through it the more it loses. Beer-Lambert's law
says by how much: after a distance d, a share exp(-a d) of each colour is left,
where a is how strongly the glass absorbs that colour. Green glass absorbs red
and blue strongly and green hardly at all.

That needs only one change, because a ray inside the glass is already traced on
its own. When shade follows a ray from inside the ball to the far wall, t is
exactly the distance it crossed, so the colour it brings back is multiplied by
exp(-a t), channel by channel. A ray that bounces around inside is several such
crossings, and each is charged for its own length. The thick middle of the ball
comes out deep and the thin rim pale, with no special case for either.

`-g R,G,B` sets a for the ball in the scene, as in `-g 1.5,0.1,1.5` for green.
The default stays clear and draws the picture above unchanged. The shadow is
still grey: shadow rays carry one number, not a colour, and a tinted shadow
would need them to carry three.

The check works the answer out by hand rather than by tracing. From the ball's
centre, looking level, the light leaves after one radius; head on, 4% reflects
back in and leaves after two more radii, and so on. That makes the share kept a
short series in 0.04 and exp(-a r), which the traced answer must match within
1e-4 for three sizes of ball, while a channel with a = 0 must not change at all.
From outside through the middle, the 4% reflected off the front is never
tinted, and the rest leaves after one width, two, three. That ratio is checked
within 5e-4, since each ray starts 1e-3 off the surface and crosses that much
less glass. The lamp is moved straight below for it, because a highlight on the
glass is not light let through.

Six breakages; all six fail the check. The first draft of the check missed the
flag being dropped on the command line, because it looked only at the picture's
size. It now also checks that the picture changes. The first bound was also
wrong: looking straight up from the centre, the 4% that bounces back in comes
out facing the white part of the sky, which is brighter in red than the blue
part overhead, so the share was not simply exp(-a r). Looking level puts the
same sky on both sides.

## Input that used to crash it

Three kinds of OBJ line ended the program with a bare Python error and no line
number. A face whose three corners lie on one line has a cross product of
length 0, and turning that into a unit normal divided by zero. Exporters
leave such faces in quite often. No ray can hit a face with no area, so it is
now dropped. A `vn 0 0 0` normal did the same. It points nowhere, so it is now
kept as missing, and a face that uses it is shaded flat. A `v` line with only
two numbers failed on the missing third with `IndexError`. It now gets the
same "line N" error as every other bad line.

On the command line, `-s 0` divided by zero when it averaged the samples, and
`-w 0` or `-H 0` wrote a PNG 0 pixels wide, which the PNG standard forbids and
no viewer opens. A negative size failed inside `struct.pack`, and a missing or
mistyped value raised a traceback. Every value now goes through one `flag`
helper that exits with a one-line message, followed by a check that the sizes
and sample count are at least 1.

Each of the five guards was taken out in turn, and the tests failed each time.

## nan and inf on the command line

Python's `float()` reads "nan" and "inf", and nan fails every comparison, so
`-a nan` slipped past the check that the aperture is 0 or more. Every lens ray
then had a nan origin, and the picture came out solid white with no error.
`-g nan,0,0` tinted part of the ball wrongly in the same way, and inf passed
too. `-a`, `-f`, `-l` and `-g` must now be finite, or the command stops with
one line saying so. The closing line also said "1 samples per pixel" for
`-s 1`; it now says "1 sample". `test_raytracer.py` runs four such flags and the
`-s 1` line, and fails on the old code.

## An output that cannot be written

`-o` named a file that was only opened once the render was done, so a typo in
the folder threw a traceback after minutes of work and the picture was lost.
The command line now opens the file for appending (which does not wipe an old
render) before it starts, and removes it again if it was not there before.
The final write is caught too, in case the disk fills while rendering. The
test asks for a 640-pixel, 16-sample render into a missing folder with a
30-second limit: the old code is still rendering when the limit runs out.

## Your own model, with -m

`load_obj` could read OBJ files, but nothing on the command line used it, so the only meshes were the ones in the code. `-m FILE.obj` loads one in the red ball's place: it is read once at scale 1 to find its box, then again scaled so its longest side is 1.6 (the ball's width), centred on where the ball stood, with its lowest point on the floor. It takes the ball's colour and shine. A file that is missing or not OBJ stops before rendering, with one line.

Faces must wind counter-clockwise seen from outside, as OBJ says; a face wound the other way has its normal pointing in and comes out dark. On Windows each worker process starts from a fresh import, so the model given to the main process would not be in theirs. `render` hands the path to the pool's initializer and each worker loads it too. The test catches that: with 3 processes the picture must match 1 process byte for byte, and without the initializer it shows the ball.

## Moving the eye

The camera sat at one fixed spot, so the scene could only ever be seen from
there. `-e X,Y,Z` moves the eye, which keeps looking at the same point in the
red ball. The camera's right is the view direction crossed with straight up,
so an eye on that point or straight above or below it has no right at all, and
is refused with a reason instead of dividing by zero. The lens's default focus
was the fixed distance from the old eye to that point; it is now worked out
from whichever eye is used, or a moved eye would blur the thing it looks at.

The eye goes to the worker processes inside each row's job, as the lens and
glass settings do. The test renders from (0, 4, 2) on one core and on three
and gets the same PNG, different from the usual picture, while passing the
usual eye changes nothing. It checks the default focus against the new
distance and refuses three eyes on the vertical through the target. Rows
ignoring the eye and the focus staying at the old distance are each caught.

## Unknown flags

Every flag takes one value, so the arguments come in pairs. A first word of a
pair that is not one of the eleven flags used to be skipped, so a typo like
`-x 3` or `--width 640` rendered the default picture for minutes and wrote it
without complaint. It is now a one-line error before any work starts, and
`--help` prints the usage line.

The test runs `-x 1`, `--width 9`, a trailing `-q` and a stray word, each of
which must exit 1 with "not a flag", and `--help`, which must exit 0 and print
the usage. Two breakages fail it: turning the flag check off, and dropping the
`--help` branch.

## Continued OBJ lines

The OBJ format lets a line end in a backslash and go on in the next, which exporters use for faces with many corners. `load_obj` read the two halves as separate lines, so the first ended in a stray `\` that is not a number and the model was refused. The lines are now joined first, and an error is reported under the line the statement began on.

The test reads a quad and a vertex split across lines and checks the triangles are exactly those of the same model on one line, and that a bad index on a joined face names its first line. Not joining at all, and joining but reporting the last line, each fail it.

## Backslashes in comments

A comment that ended in a backslash, such as `# exported from C:\models\`, joined the next line to itself, so that line, often the first vertex, vanished and every face index after it was off by one. Comments are now cut off before the line is checked for a trailing backslash.

The test reads a model with a comment ending in a backslash before its vertices and another on a vertex line, and expects the one triangle. Checking for the backslash before cutting the comment fails it with a face index naming nothing.
