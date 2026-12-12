"""Small word lists the recognisers use (ADR-031). Kinds of words, never test values.

COMMON_CAPITALISED: words that are often capitalised in claim text (sentence starts,
headings, domain terms, car makes, months) and are not names on their own. A run of
capitalised words is masked as a name unless every word in it is listed here, so adding a
word here can only make the name rule mask less: add one only when it is never part of a
person's name.

MEDICAL_TERMS: words that make a phrase a diagnosis. Generic words (injury, hurt, pain,
hospital), body parts on their own (shoulder, knee: "the hard shoulder" is a road) and
words with an everyday motor meaning (disc, tear, cast, burn) are left out on purpose: a
coverage decision needs "no injury" and the accident facts to stay readable. Body parts
are masked next to a medical term or an injury word (BODY_PARTS); the cue rule ("treated
for", "diagnosed with") masks whatever follows it.
"""

from __future__ import annotations


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Registration state and union territory codes (plates and driving licences).
STATE_CODES = _words(
    "AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR "
    "PB PY RJ SK TN TR TS UK UP WB"
)

COMMON_CAPITALISED = (
    # function words and pronouns, capitalised at the start of a sentence
    _words(
        "a an the and or but if of in on at to for from by with without as is are was were "
        "be been i me my mine we our us you your he him his she her they them their it its "
        "this that these those there here who whom whose which what when where why how all "
        "any each every no not yes ok okay please kindly also then so"
    )
    # letters, e-mails and calls
    | _words(
        "dear sir madam sirs team regards sincerely faithfully truly yours thanks thank "
        "hello hi good morning afternoon evening greetings respected subject re fwd fw cc "
        "bcc date sent attached attachment enclosed note"
    )
    # roles and organisations
    | _words(
        "agent caller customer claimant insured insurer holder driver owner witness surveyor "
        "adjuster officer manager executive representative support desk centre center "
        "service services company limited ltd pvt private public india indian bank branch"
    )
    # insurance terms, add-ons and policy wording
    | _words(
        "motor motors claim claims policy policies insurance general account accounts "
        "number no ref reference accident incident collision loss damage damages own third "
        "party theft fire flood cyclone storm total partial estimate supplementary invoice "
        "bill receipt report reports statement form details detail summary page copy "
        "original scan cashless reimbursement survey approval approved pending review "
        "status amount sum rs inr gst tax cgst sgst igst rupees lakh lakhs crore payment "
        "payee refund excess deductible premium cover coverage add addon zero depreciation "
        "nil od tp pa ncb idv protect protection return roadside assistance consumables "
        "hydrostatic lock key replacement personal accident tyre tire mechanical electrical "
        "breakdown schedule clause exclusion exclusions definition definitions condition "
        "conditions endorsement vehicle declared value"
    )
    # identifiers and contact words
    | _words("upi ifsc pan aadhaar kyc otp sms email mail phone mobile call")
    # vehicles, parts and places on a road
    | _words(
        "car bike truck scooter garage workshop dealer dealership repair repairs paint "
        "painting parts labour labor spare spares front rear left right side bumper boot "
        "lid door bonnet hood windscreen windshield headlamp headlight tail lamp mirror "
        "panel fender wheel glass engine chassis frame registration licence license "
        "driving permit fitness road highway street lane signal junction parking police "
        "station fir hospital clinic doctor medical certificate"
    )
    # car makes and models (not people)
    | _words(
        "maruti suzuki hyundai tata mahindra honda toyota kia renault nissan skoda "
        "volkswagen ford mg jeep bmw audi mercedes benz swift baleno dzire creta venue "
        "nexon punch harrier scorpio thar xuv innova city amaze seltos sonet kwid"
    )
    # dates
    | _words(
        "monday tuesday wednesday thursday friday saturday sunday today yesterday tomorrow "
        "january february march april may june july august september october november "
        "december jan feb mar apr jun jul aug sep sept oct nov dec"
    )
    | _words("north south east west new old main first second third")
)

# Words that introduce a person's name (the next one to four capitalised words are masked).
NAME_TITLES = ("mr", "mrs", "ms", "miss", "dr", "shri", "sri", "smt", "kumari", "master")

MEDICAL_TERMS = _words(
    "whiplash fracture fractures fractured concussion sprain sprains sprained strain "
    "laceration lacerations contusion contusions bruise bruises bruising abrasion abrasions "
    "dislocation dislocated haemorrhage hemorrhage haematoma hematoma trauma traumatic "
    "spondylosis spondylitis herniation herniated ligament meniscus amputation amputated "
    "paralysis paraplegia quadriplegia coma stitches sutures cervical lumbar thoracic "
    "spinal vertebra vertebrae diabetes diabetic hypertension asthma epilepsy cardiac "
    "arrhythmia stroke pregnancy pregnant cancer tumour tumor hiv hepatitis tuberculosis "
    "depression anxiety ptsd surgery surgical icu ventilator physiotherapy"
)

# Masked only next to a medical term ("sprained ankle") or an injury word ("knee injury").
BODY_PARTS = _words(
    "head neck back chest shoulder shoulders arm arms elbow wrist hand hands finger fingers "
    "hip hips leg legs knee knees ankle ankles foot feet toe toes rib ribs skull spine "
    "pelvis femur tibia fibula radius ulna humerus clavicle collarbone scapula patella "
    "forehead jaw nose eye eyes abdomen brain"
)

# Words after which a diagnosis phrase never extends leftwards (and lower-case names stop).
FUNCTION_WORDS = _words(
    "a an the and or but of in on at to for with by from as was were is are be been being "
    "he she i we they my his her our their had has have got treated diagnosed this that "
    "which who also no not without nil neither nor denied negative any"
)

# Street words that make a numbered phrase an address.
STREET_WORDS = tuple(
    "Road Rd Street St Lane Ln Nagar Marg Avenue Ave Salai Colony Layout Cross Main Block "
    "Sector Phase Apartment Apartments Residency Enclave Extension Bazaar Chowk Gali Veedhi "
    "Puram Pet Halli Flat Plot Floor House Villa Tower".split()
)

# A six-digit number after one of these words is an amount, not a PIN code.
MONEY_WORDS = _words(
    "rs inr rupees amount total estimate estimated cost costs bill paid pay quote quoted "
    "value idv sum price charge charges premium excess no number"
)
