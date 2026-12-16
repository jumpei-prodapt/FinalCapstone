"""Small word lists the recognisers use (ADR-031). Kinds of words, never test values.

COMMON_CAPITALISED: words that are often capitalised in claim text (sentence starts,
headings, domain terms, car makes, months) and are not names on their own. A run of
capitalised words is masked as a name unless every word in it is listed here, so adding a
word here can only make the name rule mask less: add one only when it is never part of a
person's name.

PLACE_NAMES: localities and cities that are never part of a person's name. They count as
common words only in a run of capitalised words with no cue (ADR-094), never after a name
cue or an initial, so "Driver: Thane" is still masked.

BUSINESS_SUFFIXES: words that end a motor-trade business name ("Sample Auto Works"), so the
name rule leaves the business readable (ADR-094).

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
    "PB PY RJ SK TG TN TR TS UK UP WB"  # TG: Telangana since 2024, beside TS (ADR-138)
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

# Localities and cities that are never part of a person's name (ADR-094), so a place
# written next to a common capitalised word ("Velachery Date of accident" once a chunk
# joins two lines) is not read as a name. A place that is also a name or a name word is
# left out on purpose: Anna (Anna Nagar), Ashok (Ashok Nagar), Besant (Besant Nagar) and
# Salem. A place not listed here is still masked when it stands next to a capitalised
# word, as before (fail closed, W99). tests/unit checks the list shares no word with the
# name lists.
PLACE_NAMES = _words(
    # Chennai localities
    "chennai madras adyar velachery guindy mylapore saidapet tambaram porur egmore "
    "nungambakkam kodambakkam ambattur perungudi sholinganallur thiruvanmiyur "
    "triplicane royapettah teynampet alwarpet kilpauk chromepet pallavaram medavakkam "
    "perambur purasawalkam vadapalani virugambakkam koyambedu thoraipakkam "
    # cities
    "mumbai bombay delhi bengaluru bangalore hyderabad secunderabad kolkata calcutta "
    "pune ahmedabad coimbatore madurai tiruchirappalli trichy vellore kochi cochin "
    "thiruvananthapuram trivandrum mysuru mysore mangaluru mangalore jaipur lucknow "
    "noida gurugram gurgaon thane nagpur nashik visakhapatnam vijayawada bhubaneswar "
    "chandigarh indore bhopal patna ranchi guwahati puducherry pondicherry"
)

# Words that end a motor-trade business name (ADR-094): "<1-3 capitalised words>
# <suffix>" is an organisation, not a person, unless a head word is a title or a listed
# name word, or the name follows a name cue (recognisers.organisations).
BUSINESS_SUFFIXES = (
    "Auto Works",
    "Motor Works",
    "Body Works",
    "Body Shop",
    "Auto Care",
    "Car Care",
    "Car Clinic",
    "Service Centre",
    "Service Center",
    "Service Station",
    "Motors",
    "Automobiles",
    "Automotive",
    "Autos",
    "Garage",
    "Garages",
    "Workshop",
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

# Ordinary English words of claim letters, calls and survey notes that are never a
# person's name on their own (ADR-156). The name rules that read names in any case (after
# a cue, before "called" or "said", beside a listed name word) stop at one of these, or at
# a word of FUNCTION_WORDS, COMMON_CAPITALISED or NAME_TITLES, so "insured vehicle",
# "spoke to the surveyor" and "rajesh called" keep their ordinary words. Written from
# general English and the claim vocabulary, not from test sentences; tests/unit checks that
# it shares no word with the name lists. A word missing here can be masked as a name when
# it follows a cue (over-masking, measured in evidence/pii-recall.md).
ORDINARY_WORDS = _words(
    # pronouns, determiners, quantities, people in general
    "me myself us ourselves yourself him himself herself them themselves it itself "
    "someone somebody anyone anybody everyone everybody nobody none nothing something "
    "anything everything one ones two three four five six seven eight nine ten both "
    "either other others another same such some many much more most few less least "
    "several only own just even still yet very too quite rather again ever never always "
    "sometimes often once twice already soon now later earlier before after ago "
    "person people family relative relatives friend friends neighbour neighbours "
    "neighbor neighbors colleague colleagues relation husband wife son daughter father "
    "mother brother sister uncle aunt cousin nephew niece spouse child children kid kids "
    "boy girl man woman men women gentleman lady ladies guy sir madam ji"
    # auxiliaries, modals, common verbs and their forms
    " am do does did done doing can could will would shall should may might must need "
    "needs needed get gets getting go goes went gone going come comes came coming see saw "
    "seen look looked looking make made making take took taken taking give gave given "
    "giving keep kept put let say says said tell told ask asked asking know knew known "
    "think thought want wanted wants like liked try tried trying use used using find "
    "found send sent sending call called calling calls phoned rang spoke spoken speak "
    "talked talk inform informed informing intimated intimate report reported reporting "
    "state stated confirm confirmed request requested requesting reply replied mention "
    "mentioned visit visited visiting meet met wrote write writing submit submitted "
    "attach attaching enclose enclosing process processed processing settle settled "
    "arrange arranged check checked inspect inspected repair repaired replace replaced "
    "hit hits struck crashed collided damaged broken broke cracked dented scratched "
    "stolen parked driving drove driven riding rode stop stopped stopping turn turned "
    "turning reverse reversing overtaking overtook skidded lost happened occurred caused "
    "towed lodged filed registered issued paid pay paying received receive waiting wait "
    "regarding concerning following attached enclosed signed agreed refused denied "
    "accepted rejected approved cancelled closed opened opening open close help helped "
    "share shared sharing update updated forward forwarded note noted kindly please "
    "sorry unable able sure aware glad happy unhappy sad thankful grateful"
    # adjectives and adverbs of claim text
    " good bad poor fine okay heavy light minor major severe serious small big large "
    "huge little long short high low full empty fast slow late early wrong correct "
    "true false real fake actual exact approx approximately nearly about around almost "
    "near far next last previous current present above below behind ahead inside "
    "outside across along against between beside opposite immediately urgent urgently "
    "quickly properly completely totally partially fully badly slightly further "
    "together alone safe unsafe injured hurt fit unfit available unavailable ready "
    "valid invalid due same different separate entire whole self na unknown applicable "
    "provided drunk sober because since while unless though although whether however "
    "therefore hence thus till until upto via per than"
    # things, places and events of a motor claim
    " vehicle vehicles auto autorickshaw rickshaw bus lorry van tempo tractor jeep cab "
    "taxi suv sedan hatchback two wheeler four wheeler motorcycle cycle tow crane "
    "pole wall tree divider pothole speed breaker gate pillar building shop market "
    "temple school office home house flat apartment society village town city place "
    "spot site area location route way traffic signal accident mishap incident event "
    "case matter issue problem complaint query feedback info information document "
    "documents papers proof photos photo pictures picture video images image file "
    "files copy copies letter mail message whatsapp sms call callback number contact "
    "address id card care centre center desk help helpline toll free service time "
    "times day days week weeks month months year years hour hours minute minutes "
    "morning night noon evening tonight date period rain water night smoke cost costs "
    "price money cash cheque transfer neft rtgs imps work job part parts item items "
    "total balance damage damages loss injury injuries treatment hospital bill bills "
    "estimate estimates quotation quote quotes survey surveyor inspection assessment "
    "settlement decision approval rejection reason reasons details detail question "
    "questions answer answers response side front back top bottom middle centre corner "
    "edge end start beginning lawyer advocate mechanic technician manager staff "
    "employee boss doctor nurse officer constable inspector cop police person driver "
    "owner customer client agent broker dealer insurer company name names surname "
    "father's mother's husband's"
    # salutations and closings beyond COMMON_CAPITALISED
    " regards best warm kind thanking yours faithfully sincerely truly respectfully "
    "cordially cheers"
    # insurers, banks and authorities named after "spoke to", "on behalf of", "reported by"
    " hdfc icici lombard ergo bajaj allianz aig rto rsa sbi lic iffco tokio cholamandalam "
    "chola kotak acko digit reliance oriental united national assurance insurers banks "
    "irdai thana chowki"
    # more verbs in the past tense, and words of forms and offices
    " added advised allowed answered appeared applied arrived assumed avoided borrowed "
    "braked brought bumped carried caught changed cleaned climbed collected crossed "
    "decided delivered described dropped entered escaped explained failed fell felt "
    "fixed followed forgot guessed handed heard held hurried jumped knocked landed "
    "learned lifted listened lived loaded locked moved noticed offered ordered owned "
    "passed picked placed planned played pressed promised pulled pushed raised reached "
    "realised realized recalled recovered remembered removed rented reversed rushed "
    "saved seemed served shifted shouted showed slipped smashed started stayed suffered "
    "suggested supported suspected swerved switched threw touched travelled traveled "
    "waited walked warned washed watched worked worried facts fact official officials "
    "passerby passersby individual mismatch mismatched discharge voucher authorised "
    "authorized showroom department dept division advisor adviser operator stationary"
)

# Hinglish written in Latin letters, as calls and notes give it ("driver ne bola", "gaadi
# garage mein hai"). A name rule stops at one of these only in lower case: a capitalised or
# ALL-CAPS "Ka", "Pe" or "SE" is more often a piece of a misread name than a Hindi word
# (review of ADR-156, 2026-12-16). Honorifics that are part of names ("bhai", "ben",
# "saab") are left out.
HINGLISH_WORDS = _words(
    "ne ka ki ke ko se mein par pe hai hain tha thi raha rahi rahe gaya "
    "gayi gaye hua hui hue ho hona kar kiya kiye karna karke "
    "bola boli bole gaadi gadi bahut pareshan koi nahi nahin haan kal "
    "aaj raat subah shaam abhi phir aur lekin kyunki toh bhi sirf "
    "wala wali wale mera meri mere tera teri uska uski uske unka "
    "unki unke hum hamara hamari aap aapka aapki chot lagi laga lage "
    "toot tooti toota khadi khada khade bheja bheji bheje diya diye dekha "
    "dekhi chala chalaya chalate chalana takkar thoka maara papa mummy beta beti "
    "yeh woh wahan yahan kya kaise kab kyun"
)

# Verbs that take a person as their subject ("rahul sharma called twice"): a run of
# name-like words in any case right before one of them is read as a name (ADR-156).
# Verbs a document can be the subject of ("the report says", "the policy states") are
# left out.
PERSON_VERBS = _words(
    "called phoned rang told informed spoke asked requested replied visited emailed "
    "messaged complained"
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
