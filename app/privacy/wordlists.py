"""Small word lists the recognisers use (ADR-031). Kinds of words, never test values.

COMMON_CAPITALISED: words that are often capitalised in claim text (sentence starts,
headings, domain terms, months) and are not names on their own. A run of capitalised words
is masked as a name unless every word in it is listed here, so adding a word here can only
make the name rule mask less: add one only when it is never part of a person's name.

MEDICAL_TERMS: words that make a phrase a diagnosis. Generic words (injury, hurt, pain,
hospital) and words with an everyday motor meaning (disc, tear, cast, burn) are left out on
purpose: a coverage decision needs "no injury" and "bodily
injury" to stay readable; the cue rule ("treated for", "diagnosed with") still masks
whatever follows them.
"""

from __future__ import annotations

# Registration state and union territory codes (plates and driving licences).
STATE_CODES = frozenset(
    "AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR "
    "PB PY RJ SK TN TR TS UK UP WB".split()
)

_COMMON = """
a an the and or but if of in on at to for from by with without as is are was were be been
i me my mine we our us you your he him his she her they them their it its this that these
those there here who whom whose which what when where why how all any each every no not
yes ok okay please kindly dear sir madam sirs team regards sincerely faithfully truly
yours thanks thank hello hi good morning afternoon evening greetings respected
subject re fwd fw from to cc bcc date sent attached attachment enclosed note
agent caller customer claimant insured insurer driver owner witness surveyor adjuster
officer manager executive representative support desk centre center service services
motor motors claim claims policy policies insurance insurer general company limited ltd
pvt private public india indian bank branch account accounts number no ref reference
vehicle car bike truck scooter accident incident collision loss damage damages own third
party theft fire flood cyclone storm total partial estimate supplementary invoice bill
receipt report reports statement form details detail summary page copy original scan
garage workshop dealer dealership service repair repairs paint painting replacement
parts labour labor spare spares front rear left right side bumper boot lid door bonnet
hood windscreen windshield headlamp headlight tail lamp mirror panel fender wheel tyre
tire glass engine chassis frame registration licence license driving permit fitness
road highway street lane signal junction parking police station fir hospital clinic
doctor medical certificate cashless reimbursement surveyor survey approval approved
pending review status amount total sum rs inr gst tax cgst sgst igst rupees lakh lakhs
crore payment payee refund excess deductible premium cover coverage add on addon zero
depreciation nil od tp pa upi ifsc pan aadhaar kyc otp sms email mail phone mobile call
monday tuesday wednesday thursday friday saturday sunday today yesterday tomorrow
january february march april may june july august september october november december
jan feb mar apr jun jul aug sep sept oct nov dec
north south east west new old main first second third
"""
COMMON_CAPITALISED = frozenset(_COMMON.split())

# Words that introduce a person's name (the next one to four capitalised words are masked).
NAME_TITLES = ("mr", "mrs", "ms", "miss", "dr", "shri", "sri", "smt", "kumari", "master")

MEDICAL_TERMS = frozenset(
    """
    whiplash fracture fractures fractured concussion sprain sprains sprained strain
    laceration lacerations contusion contusions bruise bruises bruising abrasion abrasions
    dislocation dislocated haemorrhage hemorrhage haematoma hematoma trauma traumatic
    spondylosis spondylitis herniation herniated ligament
    meniscus amputation amputated paralysis paraplegia quadriplegia coma
    stitches sutures cervical lumbar thoracic spinal spine vertebra vertebrae skull
    rib ribs pelvis pelvic femur tibia fibula radius ulna humerus clavicle collarbone
    scapula patella ankle wrist elbow shoulder knee hip
    diabetes diabetic hypertension asthma epilepsy cardiac arrhythmia stroke
    pregnancy pregnant cancer tumour tumor hiv hepatitis tuberculosis depression anxiety
    ptsd surgery surgical icu ventilator physiotherapy
    """.split()
)
