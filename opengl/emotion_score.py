"""The ordered, looping performance for the GNM Emotional sequence."""
from dataclasses import dataclass

from gnm.shape.semantic_sampler import Expression as E


@dataclass(frozen=True)
class Beat:
    name: str
    seconds: float
    attack: float
    expression: tuple
    gaze: tuple  # Yaw and elevation in degrees, relative to the starting head.
    tilt: tuple  # Neck pitch and roll, independent of eye-driven head yaw.
    accent: tuple  # Onset in seconds, region, expression and strength.
    eyes: tuple = ()  # Optional independent upper-face blend.
    gesture: str = ""


# Vertical offsets in millimetres on top of the learned poses. The columns
# follow the brows from screen left to right, then the two mouth corners and
# the change in lid opening. The centre of the lips stays on the learned pose.
LANDMARK_OFFSETS = {
    #                  outer arch inner   inner arch outer   lips L/R    lids
    "Skepticism":     ( .1,  .3,  .2,      .5,  2.8,  1.7,   -.5, .5,    .3),
    "Confusion":      (1.7, 2.1,  .6,     -.3,  -.1,   .1,   -.8,-.4,    .7),
    "Doubt":          (-.3,  .3, 1.4,     1.3,   .2,  -.3,  -1.6,-.9,    .1),
    "Disbelief":      (1.4, 2.0,  .7,     1.0,  1.4,  1.0,  -1.1,-.8,    .5),
    "Unease":         (-.2,  .4, 1.6,     1.6,   .4,  -.2,   -.9,-.9,    .5),
    "Alarm":          ( .4,  .8, 1.2,     1.2,   .8,   .4,   -.3,-.3,    .8),
    "Fear":           (-.5,  .8, 2.6,     2.6,   .8,  -.5,  -1.5,-1.5,  1.6),
    "Irritation":     ( .5,  .2, -.8,     -.8,   .2,   .5,   -.5,-.5,   1.0),
    "Anger":          (1.1,  .9,-1.1,    -1.1,   .9,  1.1,  -1.8,-1.8,  2.9),
    "Disappointment": (-.8,  .2, 1.9,     1.9,   .2,  -.8,  -2.2,-2.2,   .1),
    "Sadness":        (-.8,  .7, 3.6,     3.6,   .7,  -.8,  -3.4,-3.4,   .3),
    "Vulnerability":  (-.6,  .4, 2.4,     2.4,   .4,  -.6,  -1.6,-1.6,   .2),
    "Hope":           ( .1,  .4, 1.1,     1.1,   .4,   .1,    .6, .6,    .2),
    "Playfulness":    ( .7, 1.4,  .5,      .1,   .1,   .0,   1.0, .1,    .0),
    "Delight":        ( .6,  .7,  .4,      .4,   .7,   .6,   1.5,1.5,    .3),
    "Laughter":       ( .1,  .1,  .2,      .2,   .1,   .1,   1.4,1.4,    .0),
}


BEATS = (
    # A listener hears unexpected news. Preserve the original seven reactions.
    Beat("Listening", 4.1, 1.3, ((E.SQUINT,.06),), (1,0), (0,0),
         (.95,"left",E.SURPRISE,.23)),
    Beat("Curiosity", 3.8, .83, ((E.SURPRISE,.30),(E.MOUTH_LEFT,.07)), (13,4), (-1,3),
         (.55,"left",E.SURPRISE,.23)),
    Beat("Surprise", 2.2, .22, ((E.SURPRISE,.88),), (25,6), (-3,0),
         (.10,"left",E.SURPRISE,.23)),
    Beat("Concern", 5.2, .95, ((E.CORNERS_DOWN,.58),(E.COMPRESS_FACE,.19),(E.SQUINT,.15)), (15,-6), (2,-2),
         (1.55,"mouth",E.LIPS_ROLL_IN,.18)),
    Beat("Relief", 4.3, 1.4, ((E.HAPPY,.25),(E.SQUINT,.12)), (-3,-2), (3,1),
         (.65,"right",E.HAPPY,.24)),
    Beat("Amusement", 5.2, .9, ((E.HAPPY,.53),(E.SMILE_WIDE,.44)), (1,1), (-1,-3),
         (1.25,"right",E.HAPPY,.24)),
    Beat("Composure", 4.6, 1.9, ((E.HAPPY,.13),), (0,0), (0,0),
         (1.1,"mouth",E.LIPS_ROLL_IN,.18)),

    # The details don't quite add up.
    Beat("Recognition", 3.5, .47, ((E.HAPPY,.34),(E.SURPRISE,.19)), (-11,3), (-2,1),
         (.36,"right",E.SURPRISE,.32), gesture="nod"),
    Beat("Intrigue", 4.6, .75, ((E.MOUTH_RIGHT,.22),(E.FUNNELER,.17)), (-22,5), (-1,-4),
         (1.3,"left",E.SQUINT,.33), eyes=((E.SURPRISE,.44),)),
    Beat("Skepticism", 4.4, .84, ((E.MOUTH_LEFT,.39),(E.LIPS_ROLL_IN,.22)), (-10,0), (2,5),
         (1.35,"mouth",E.PUCKER,.15), eyes=((E.SQUINT,.46),), gesture="brow"),
    Beat("Confusion", 4.2, .68, ((E.CORNERS_DOWN,.32),(E.MOUTH_RIGHT,.19),(E.SURPRISE,.21)), (8,2), (1,-5),
         (1.7,"right",E.SURPRISE,.36), eyes=((E.COMPRESS_FACE,.22),(E.SQUINT,.21))),
    Beat("Doubt", 4.8, 1.05, ((E.LIPS_ROLL_IN,.46),(E.CORNERS_DOWN,.27)), (16,-6), (3,-2),
         (2.1,"mouth",E.MOUTH_LEFT,.18), eyes=((E.SQUINT,.24),), gesture="shake"),
    Beat("Realization", 2.9, .34, ((E.SURPRISE,.52),(E.FUNNELER,.21)), (0,2), (-3,0),
         (.19,"left",E.SURPRISE,.24), gesture="nod"),
    Beat("Disbelief", 4.3, .61, ((E.STRETCH_FACE,.23),(E.CORNERS_DOWN,.28)), (-5,1), (-2,3),
         (1.25,"mouth",E.LIPS_ROLL_IN,.28), eyes=((E.SURPRISE,.62),), gesture="shake"),

    # A threat, a recoil and an effort to regain control.
    Beat("Unease", 4.8, 1.18, ((E.LIPS_ROLL_IN,.34),(E.PLATYSMA,.24)), (14,-3), (2,1),
         (2.3,"right",E.SQUINT,.18), eyes=((E.SURPRISE,.18),(E.COMPRESS_FACE,.21))),
    Beat("Alarm", 2.4, .25, ((E.SURPRISE,.62),(E.PLATYSMA,.27)), (26,7), (-4,-1),
         (.21,"mouth",E.STRETCH_FACE,.18), eyes=((E.SURPRISE,.95),)),
    Beat("Fear", 4.1, .52, ((E.PLATYSMA,.43),(E.CORNERS_DOWN,.26),(E.STRETCH_FACE,.21)), (16,2), (-2,-3),
         (1.6,"mouth",E.FUNNELER,.14), eyes=((E.SURPRISE,.72),(E.COMPRESS_FACE,.18))),
    Beat("Aversion", 3.4, .55, ((E.DISGUST,.65),(E.MOUTH_LEFT,.13)), (-9,-4), (-3,6),
         (.83,"right",E.SQUINT,.23)),
    Beat("Irritation", 4.2, .86, ((E.SNARL,.25),(E.LIPS_ROLL_IN,.37)), (2,0), (2,0),
         (1.52,"mouth",E.MOUTH_RIGHT,.16), eyes=((E.COMPRESS_FACE,.42),(E.SQUINT,.16))),
    Beat("Anger", 3.9, .7, ((E.SNARL,.57),(E.COMPRESS_FACE,.31)), (0,1), (4,-1),
         (1.05,"mouth",E.PLATYSMA,.19), eyes=((E.COMPRESS_FACE,.63),(E.SQUINT,.22))),
    Beat("Restraint", 5.1, 1.22, ((E.LIPS_ROLL_IN,.60),(E.COMPRESS_FACE,.16)), (5,-9), (5,0),
         (2.11,"mouth",E.PUCKER,.13), eyes=((E.SQUINT,.33),), gesture="exhale"),

    # Let the tension drop, then reconnect.
    Beat("Disappointment", 5.2, 1.3, ((E.CORNERS_DOWN,.69),(E.MOUTH_RIGHT,.11)), (-8,-8), (4,-3),
         (1.76,"mouth",E.LIPS_ROLL_IN,.26), gesture="shake"),
    Beat("Sadness", 5.7, 1.65, ((E.CORNERS_DOWN,.77),(E.PLATYSMA,.14)), (-13,-11), (7,-2),
         (2.8,"mouth",E.PUCKER,.17), eyes=((E.CORNERS_DOWN,.57),(E.SQUINT,.14))),
    Beat("Vulnerability", 4.8, .95, ((E.CORNERS_DOWN,.44),(E.SURPRISE,.17)), (-2,2), (3,2),
         (1.9,"mouth",E.LIPS_ROLL_IN,.32), eyes=((E.SURPRISE,.29),(E.CORNERS_DOWN,.42))),
    Beat("Reflection", 5.4, 1.55, ((E.PUCKER,.22),(E.MOUTH_LEFT,.17)), (22,-5), (1,4),
         (2.33,"left",E.SQUINT,.18), eyes=((E.SQUINT,.27),)),
    Beat("Acceptance", 4.2, 1.1, ((E.LIPS_ROLL_IN,.21),(E.HAPPY,.11)), (1,-2), (2,0),
         (1.85,"right",E.HAPPY,.14), gesture="nod"),
    Beat("Hope", 4.4, 1.18, ((E.HAPPY,.29),(E.SURPRISE,.14)), (6,6), (-2,2),
         (1.12,"mouth",E.SMILE_WIDE,.12), eyes=((E.SURPRISE,.38),)),
    Beat("Gratitude", 5.2, 1.36, ((E.HAPPY,.55),(E.SQUINT,.16)), (0,0), (1,2),
         (1.57,"mouth",E.LIPS_ROLL_IN,.15), gesture="nod"),

    # Warmer, playful responses resolve back into the opening listening pose.
    Beat("Shyness", 4.3, .85, ((E.HAPPY,.43),(E.MOUTH_LEFT,.23)), (-14,-9), (5,5),
         (1.37,"mouth",E.LIPS_ROLL_IN,.25)),
    Beat("Playfulness", 3.7, .69, ((E.HAPPY,.47),(E.MOUTH_RIGHT,.25)), (-3,2), (-1,-4),
         (1.24,"left",E.WINK_LEFT,.76), gesture="brow"),
    Beat("Anticipation", 3.6, .84, ((E.LIPS_ROLL_IN,.29),(E.HAPPY,.24)), (12,5), (-1,1),
         (1.48,"left",E.SURPRISE,.23), eyes=((E.SURPRISE,.43),)),
    Beat("Delight", 3.3, .45, ((E.SMILE_WIDE,.63),(E.HAPPY,.35)), (3,3), (-3,3),
         (.47,"right",E.SURPRISE,.23), eyes=((E.HAPPY,.47),(E.SURPRISE,.38))),
    Beat("Laughter", 4.8, .56, ((E.SMILE_WIDE,.74),(E.HAPPY,.29)), (0,0), (-4,2),
         (.65,"right",E.HAPPY,.19), eyes=((E.HAPPY,.52),(E.SQUINT,.36)), gesture="laugh"),
    Beat("Embarrassment", 3.9, .97, ((E.HAPPY,.34),(E.LIPS_ROLL_IN,.37)), (17,-9), (6,-4),
         (1.58,"mouth",E.MOUTH_LEFT,.15), eyes=((E.HAPPY,.48),)),
    Beat("Affection", 5.4, 1.28, ((E.HAPPY,.45),(E.PUCKER,.095)), (0,1), (1,4),
         (2.45,"right",E.HAPPY,.18), eyes=((E.HAPPY,.38),(E.SQUINT,.16))),
    Beat("Serenity", 5.8, 1.85, ((E.HAPPY,.12),(E.SQUINT,.08)), (0,0), (0,0),
         (1.96,"mouth",E.LIPS_ROLL_IN,.08), gesture="exhale"),
    Beat("Thinking", 8.6, 1.08, ((E.LIPS_ROLL_IN,.09),(E.PUCKER,.04)), (0,-5), (3,-1),
         (7.55,"left",E.SURPRISE,.10), eyes=((E.SQUINT,.18),), gesture="breathe"),
)
