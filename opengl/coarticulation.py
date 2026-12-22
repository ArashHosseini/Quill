"""Continuous, rule-based English coarticulation without trained weights."""
import base64

import numpy as np

RATE = 50
# Normalize US English eSpeak phones to shared articulation targets.
PHONES = {p: target for target, phones in {
    "sil":"_ _: ||", "breath":";", "@":"@ @2 @L @r @- a#", "@@":"3 3:",
    "a":"{", "aa":"a aa A A:", "i":"I I2", "ii":"i:", "iy":"i", "e":"E e e: E:",
    "u":"U", "uh":"V", "uu":"u u:", "o":"0", "oo":"O O2 O: o",
    "ai":"aI aI@", "ow":"aU aU@", "ei":"eI", "oi":"OI", "ou":"oU @U",
    "i@":"i@", "eir":"e@ E@", "r":"r r- R", "dh":"D", "th":"T", "sh":"S",
    "zh":"Z", "ch":"tS", "jh":"dZ", "ng":"N", "y":"j", "t":"t t# ?", "d":"d d2 t2",
    "n":"n n-", "l":"l l- L", "h":"h", "g":"g", "k":"k x", "w":"w",
    "p":"p", "m":"m", "b":"b", "s":"s", "z":"z", "f":"f", "v":"v"
}.items() for p in phones.split()}


def canonical(raw):
    phone = raw.lstrip("',%=")
    if len(phone)>1 and phone.endswith("3"):
        phone = phone[:-1]
    return PHONES.get(phone, {"O@":"oo","A@":"aa","U@":"u"}.get(phone,"@"))


# Authored targets in mm. Each row describes lip protrusion, opening, jaw
# descent and (forward, up) offsets for tongue tip, blade and dorsum.
REST = (0, 0, 0, 0,0, 0,0, 0,0)
GESTURES = {phone: target for phones,target in (
    ("sil breath", REST),
    ("@ @@ uh h", (0,6,3, 0,-1, 0,0, 0,0)),
    ("a aa", (-.5,15,10, 0,-4, 0,-3, -1,-2)),
    ("e", (-.9,9,5, 1,-2, 2,2, 1,3)),
    ("i ii iy y", (-1.6,4,2, 1,-2, 3,4, 2,5)),
    ("u uu w", (2.9,4,2, -2,-1, -2,2, -3,5)),
    ("o oo", (2,9,5, -1,-3, -1,0, -3,3)),
    ("b m p", (.25,0,1, 0,0, 0,0, 0,0)),
    ("f v", (-.5,3,1, 0,0, 0,0, 0,0)),
    ("th dh", (0,4,2, 5,2, 3,1, 0,0)),
    ("t d n l", (0,4,2, 3,5, 2,4, 0,1)),
    ("s z", (-.7,2,1, 2,2, 2,4, 1,2)),
    ("sh zh ch jh", (1.4,4,2, 0,2, -1,5, 0,3)),
    ("r", (1,5,2, -2,3, -1,2, -1,2)),
    ("k g ng", (0,6,3, -1,-2, -1,1, -2,6)),
) for phone in phones.split()}
GLIDES = {"ai":("a","i"),"ei":("e","i"),"oi":("o","i"),"ow":("a","u"),
          "ou":("o","u"),"i@":("i","@"),"eir":("e","r")}


def gestures(spans, grid):
    """Overlap gestures with separate anticipation and release for each region."""
    total = np.zeros((len(grid),9))
    weights = np.zeros_like(total)
    # Rounding reaches across consonants more readily than tongue closures.
    advance = np.array([.089,.042,.062,.032,.032,.045,.045,.061,.061])
    release = np.array([.078,.041,.067,.039,.039,.052,.052,.070,.070])
    for start,end,phone in spans:
        parts = GLIDES.get(phone,(phone,))
        for i,label in enumerate(parts):
            width = (end-start)/len(parts)
            a,b = start+i*width,start+(i+1)*width
            region = slice(*np.searchsorted(grid,[a-.36,b+.36]))
            t = grid[region,None]
            distance = np.maximum(0,(a-t)/advance)+np.maximum(0,(t-b)/release)
            dominance = np.exp(-.5*distance**2)*min(1.,width/.06)
            if label in ("t","d","n","l","k","g","ng","th","dh"):
                dominance[:,0] *= .18
                dominance[:,3:7 if label not in ("k","g","ng") else 9] *= 3.
            elif label in ("p","b","m","f","v"):
                dominance[:,3:] *= .1
                dominance[:,1] *= 3.
            total[region] += dominance*GESTURES[label]
            weights[region] += dominance
    motion = total/np.maximum(weights,1e-8)
    protrusion,opening,jaw = motion[:,:3].T
    return np.column_stack((protrusion,.20*opening,.90*protrusion,-.80*opening,
                            0*jaw,-jaw,motion[:,3:]))


def trajectory(manifest):
    duration = manifest["duration"]
    phones = list(manifest["phones"])
    # eSpeak can put a final release and a following silence at the same mark.
    for i in range(1,len(phones)-1):
        onset,phone = phones[i]
        if onset == phones[i+1][0] and canonical(phones[i+1][1]) == "sil" and canonical(phone) != "sil":
            phones[i] = onset-min(.035,.45*(onset-phones[i-1][0])),phone
    spans = [(start,stop,canonical(phone)) for (start,phone),stop in
             zip(phones,[v[0] for v in phones[1:]]+[duration]) if stop>start]
    if not spans:
        spans = [(0.,duration,"sil")]
    if spans[0][0]>0:
        spans.insert(0,(0.,spans[0][0],"sil"))
    grid = np.arange(int(np.ceil(duration*RATE))+1)/RATE
    sensors = gestures(spans,grid)
    # Preserve acoustic timing for seals, lip bites and dental consonants.
    gates = np.zeros((len(grid),4),np.float32)
    contacts = {"m":1,"b":1,"p":1,"f":2,"v":2,"th":3,"dh":3}
    for start,end,phone in spans:
        if phone in ("sil","breath"):
            continue
        def envelope(attack,hold,release,column):
            lo = max(0,int(np.floor((start-attack)*RATE)))
            hi = min(len(grid),int(np.ceil((hold+release)*RATE))+1)
            t = grid[lo:hi]
            rise = np.clip((t-start)/attack+1,0,1)
            fall = np.clip(1-(t-hold)/release,0,1)
            phase = np.minimum(rise,fall)
            gates[lo:hi,column] = np.maximum(gates[lo:hi,column],phase**2*(3-2*phase))
        envelope(.07,end,.07,0)
        if phone in contacts:
            release = min(.035,.35*(end-start))
            envelope(.025,end-release,release,contacts[phone])
    return np.column_stack((sensors,gates)).astype(np.float32)


def prepare_speech(manifest):
    frames = trajectory(manifest)
    return dict(duration=manifest["duration"],
                frames=base64.b64encode(frames.astype("<f4").tobytes()).decode("ascii"))
