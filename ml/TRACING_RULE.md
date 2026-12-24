# Tracing rule

The text every tracer was given, word for word, for the AI-assisted tracings in `labels/`. It was fixed before any of
these tracings was made. No expert has checked the tracings. How the runs were made and combined: [README.md](README.md).

---

## Tracing rule (version 2: same classes as version 1, finer outlines)

Each photo is one slice of a guinea-pig heart after TTC staining, lying on white paper that may carry
printed lines. TTC turns living muscle red. Dead muscle stays pale. You outline areas by eye.

### Classes
- `tissue`  The outer edge of the slice. Everything inside counts as alive muscle unless painted otherwise.
            Leave out paper, printed lines, ink, and the soft shadow beside the slice. Include loose muscle flaps attached to it.
            Use more than one `tissue` shape if pieces are separate.
- `dead`    Muscle with no visible red or pink: cream, tan, off-white, yellowish or grey-beige.
- `border`  Muscle you cannot honestly call either: a pale pink wash, or cream and pink fibres mixed too finely to
            outline apart. Do not use it for lines between a clearly red and a clearly cream area; put the edge there instead.
- `alive`   Red, brick, salmon or clear pink. Only needed to paint a red island back inside a dead or border shape.
- `hole`    A real gap: you see paper through it, or a black/dark void with no readable surface. Not tissue.
            The walls and muscle bundles visible inside a chamber are muscle: class them by colour like the rest.
- `nonmuscle` Tissue that is not heart muscle and so never stains: glassy or stringy membrane, valve leaflet, tendon cord,
            fat, vessel wall. Judge by texture and shape, not only by colour. If you cannot tell it from pale muscle, treat it
            as muscle and say so in the notes.

### Colour traps
- Shadow makes cream look brown or grey. Compare with neighbours in the same shadow: is there red in it or not?
- Wet glare makes small white spots on red muscle. Those are alive.
- A thin pale rim along the outer edge can be paper glare through thin tissue. Call it dead only if it is wider than about
  6 px and clearly cream muscle; otherwise give it the class of the muscle beside it.
- Tan or orange tinge over red is still alive if red clearly shows.

### Detail
- Trace every separate patch bigger than about 8 x 8 px. Follow the real edge; no smoothing across bays or islands.
- Sharp edges (the slice's outer edge, holes, clear red/cream edges): a point every 3 to 6 px, further apart only where the
  edge is truly straight, and within about 1 to 2 px of the edge you see.
- Gradual edges have no exact position. Put the line where the colour looks halfway, a point every 5 to 8 px.
- Dead, border and other shapes are clipped to `tissue`, so they may run slightly past it, never short of it.
- Judge by looking. No thresholds, clustering, colour statistics, pixel read-outs or automatic segmentation, for any class.
- There is no expected answer. A slice may be all alive, all dead or anything between.
