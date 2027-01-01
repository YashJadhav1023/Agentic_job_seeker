"""Word and phrase tables for question_canonical. Data only: no table here answers a question.

PHRASES maps whole foreign questions to one English question. Pattern syntax (accents and case are ignored):
(a|b) one of, [x] optional, {slot} a value that question_canonical must recognise, @name a macro, ';' between patterns.
A pattern must match the complete question, so an extra clause or condition is never dropped silently."""
from __future__ import annotations

# ------------------------------------------------------------------------------------------------ English
WORDS = set("""chartered accounting vehicle vehicles forklift native tongue username 
a about above accept access accommodate accommodation accordance according account accounts accurate achieve achievement
achievements acknowledge acknowledgement acquire across active activities activity actual actually add additional address
administration administrator advance advanced advice affect affected after again against age aged agency agree agreement
ahead aid alert alerts all allow allowed almost alone along already also alternate alternative although always am ambition
amount an analysis analyst analytics and annual annually another answer answers any anyone anything anywhere applicable
applicant applicants application applications applied apply applying appoint appointment appreciate approach appropriate
approval approve approx approximate approximately april architect architecture are area areas around arrange arrangement
article as ask asked aspect assess assessment asset assigned assignment assignments assist assistance associate associated at
attach attached attachment attend attended attitude august authority authorization authorize authorized automate
automated automatic automation availability available average award away b2b bachelor bachelors back backend background
bank banking base based basic basis be because become been before beginner begin beginning behalf behavior being believe
below benefit benefits best better between beyond big birth board bond bonus both box branch brief briefly bring browse
budget build building built business businesses but button by calendar call called calling campus can candidate
candidates capability capable capacity card care career careers carry case cases caste category cause cell center centers
central certificate certificates certification certifications certified certify challenge challenges challenging change
changed changes changing channel character check checkbox checked checking checks child children choice choices choose
citizen citizens citizenship city clean clear clearance clearly click client clients close closed cloud club cluster
clusters code coding collaborate collaboration collaborative colleague colleagues collect collected collection college
combined come comfortable comfortably comment comments commission commit commitment committed common communicate
communication community commute commuting companies company compensation compete competence competency competitive
complete completed completely completing completion complex compliance comply component computer computers computing
concept concepts concern condition conditions conduct conducted confident confidential confidentiality confirm
confirmation conflict connect connected connection consent consider consideration considered consultancy consultant
consulting contact contacted contacts container containers content continue continued continuing continuous contract
contracting contractor contracts contractual contribute contribution control conversation convicted conviction
coordinate copy core corporate correct correctly cost could country countries county course courses court cover create
created creating creation credit criminal criteria critical culture currency current currently customer customers cut daily
data database databases date dates day days deadline deal december decide decision declaration declare decline deemed
define defined degree degrees delivery demand demonstrate demonstrated department departments depth describe description
design designation designed designer desire desired desk detail detailed details determine develop developed developer
developers developing development device devices did difference different difficult digital direct direction directly
director disability disabilities disabled discipline disciplines disclose disclosed disclosure discover discuss
discussion display distance distributed district diversity division do document documentation documents does doing
domain domains done dont down download draft drawn drive driver drivers driving drop drug due duration during duties duty
each earlier earliest early earn earned easily east easy economic edit education educational effective effectively
efficient effort eight either elaborate elementary eligibility eligible else elsewhere email emails embedded emergency
employ employed employee employees employer employers employment enable end ended ends engage engaged engagement engineer
engineering engineers english enjoy enough ensure enter entered enterprise entire entirely entity entry environment
environments equal equipment equity equivalent especially essential establish estimated etc ethnic ethnicity evaluate
evaluation evening event events ever every everyone everything evidence ex exact exactly exam examination example
examples excellent excited excites exciting exclusive executive existing exit expect expectation expectations expected
experience experienced experiences expert expertise experts explain explanation explore exploring export expose
exposure extend extended extension extensive extent external extra face facility fact failed failure familiar
familiarity family far father favorite feature features february feedback feel female few field fields fifth figure file
files fill filled final finance financial find fine finish finished firm first five fixed flexibility flexible fluency
fluent focus follow followed following for force foreign form formal format former formerly forms forward found four
framework frameworks free freelance freelancer frequently fresher friday friend friendly friends from full fully function
functional functions further future gain gap gender general generate generated get getting give given giving go goal goals
going good government grade graduate graduated graduating graduation grant granted great green gross group groups grow growth
guarantee guidance guide had half hand handle handled handling hands happen happy hardware has have having he head health
healthcare hear heard help helpful her here hereby high higher highest hire hired hiring his history hobbies hobby hold
holder holding holiday home homelab hope host hosted hotel hour hours house household how hybrid i id idea ideal
identification identify identity if ii iii illness image immediate immediately immigration impact implement
implementation implemented implementing important improve improvement in include included includes including income
increment indicate individual individuals industries industry influence inform information informed infrastructure initial
initiative innovation inside install installation instance instead institute institution instruction instructions
insurance integrate integration integrity intend intended interact interest interested interests interesting
intermediate intern internal international internet internship interpersonal interview interviewer interviews into
introduce introduction investigation invite involve involved involvement is issue issued issues it items its january job
jobs join joined joiner joining joint judgment july june just keep key keys kind kindly know knowing knowledge known label
labor laid language languages laptop large largest last late later latest law laws lead leader leadership leading learn
learned learning least leave leaving led left legal legally length letter level levels liability license licensed licenses
life lifecycle light like likely limit limited line link linked links linux list listed little live lived living local
locate located location locations long longer look looking looks lost lot low lower lowest machine made mail main mainly
maintain maintained maintaining maintenance major make making male manage managed management manager managers managing
manual manufacturing many march marital mark market marketing marks married master masters match material materials
mathematics matter maximum may me mean meaning means measure media medical medicine medium meet meeting meetings member
members membership memory mention mentioned mentor message messages met method methods middle might migrate migration
military mind minimum minor minute minutes miss missing mission mobile mode model models modern moment monday money
monitor monitoring month monthly months more morning most mostly mother motivate motivated motivates motivation move moved
moving mr mrs ms much multiple must mutual my name named names nation national nationality nationalities native nature near
nearest necessarily necessary need needed needs negotiable negotiate negotiation net network networking networks new
newsletter next nice night nights nine normal normally north not notes note noted notice notification notifications
notify november now number numbers object objective obligation obligations obtain obtained occupation october of off offer
offered offering offers office offices official often old older on onboarding once one ones ongoing online only onsite
open opening openings operate operated operating operation operational operations opinion opportunities opportunity option
optional options or order orders organization organizational organizations orientation origin original other others
otherwise our ourselves out outcome outline outlined outside over overall overtime own owned owner owners package page
paid paper parent parents part participate participation particular particularly parties partner partners party pass passed
passing passion passionate passport past pattern pay payment payroll peer peers pending people per percent percentage
perform performance performed performing period periods permanent permanently permission permit permits permitted
persistent person personal personally personnel persons phase phone photo physical physically pick picture pipeline pipelines
place placed placement places plan planned planning plans plant platform platforms play please plus point points police
policies policy political poor portal portfolio position positions positive possess possible possibly post postal postcode
posted posting potential practical practice practices prefer preferable preferably preference preferences preferred
prefix premise premises prepare prepared presence present presentation presently president press pressure prevent
previous previously price pride primarily primary principal principle principles prior priority privacy private probably
probation problem problems procedure procedures process processed processes processing produce product production products
profession professional professionally proficiency proficient profile profiles profit program programmer programming
programs progress project projects promote promoted promotion pronoun pronouns proof proper properly property proposal
protect protected protection proud prove proven provide provided provider provides providing province public publication
publications publish purpose purposes pursue pursuing put qualification qualifications qualified qualify quality quantity
quarter question questionnaire questions quick quickly quite race range rate rated rates rather rating reach read reading
ready real really reason reasonable reasons receive received receiving recent recently recognize recognized recommend
recommendation recommended record records recruit recruiter recruiters recruiting recruitment refer reference references
referral referred reflect refuse regard regarding regardless region regional regions register registered registration
regular regularly regulation regulations reject related relating relation relations relationship relative relatively
relatives release relevant reliability reliable religion religious relocate relocated relocating relocation remain
remember remote remotely remove remuneration renew repeat replace reply report reporting reports represent represented
reputation request requested require required requirement requirements requires requiring research reside residence resident
residential residing resign resignation resigned resolve resource resources respect respond response responses
responsibilities responsibility responsible rest restriction restrictions result results resume retain retention return
returning reveal revenue review reviewed revoke reward right rights risk role roles room rotational round rounds rule
rules run running safe safety salaries salary sale sales salutation same sample satisfied saturday save scale scan schedule
scheduled school schools science scope score screen screening script scripting scripts search second secondary secret
section sector secure security see seek seeking seen select selected selection self send senior sense sensitive sent
sentence separate september serve served server servers service services serving session set setting setup seven several sex
sexual shall share shared she sheet shift shifts short shortlisted should show showing side sign signature signed
significant similar simple simply since single sit site sites situation situations six size skill skilled skills slot small so
social society software sold sole solid solution solutions solve solving some someone something sometimes soon sorry sort
source sources south space speak speaking special specialist specialization specialized specific specifically
specification specify speed spend spent split spoken sponsor sponsored sponsorship spouse stack staff stage stakeholder
stakeholders stand standard standards start started starting startup state stated statement statements states status
statutory stay staying step steps still stock storage store stored story strategic strategy stream street strength strengths
strict strong strongest strongly structure student students studied studies study studying style subject subjects submission
submit submitted submitting subscribe success successful successfully such suffix suggest suitable summarize summary
sunday supervise supervised supervision supervisor supplement support supported supporting sure surname surrounding survey
switch system systems table tablet take taken taking talent talk target task tasks tax teach teaching team teams technical
technically techniques technologies technology telephone tell temporary ten term terms territory tertiary test tested
testing tests text than thank thanks that the their them themselves then there therefore these they thing things think third
this those though thoughts thousand three through throughout thursday thus till time timeline times timezone timing title titles
to today together told too took tool tools top topic total totally touch tough toward town track trade train trained training
transfer transferred transition transport transportation travel traveled traveling treat treatment trial trouble true truth try
tuesday turn twelve twice two type types typical typically ultimately unable unauthorized under undergo undergone
undergraduate understand understanding understood union unique unit united universities university unless until up update
updated updates upload uploaded upon upto us usage use used useful user users uses using usual usually utilize valid validity
value values variable variety various vary vendor vendors verbal verification verified verify version very veteran via
video view virtual virtualization visa visas visible vision visit visiting visitor voluntarily voluntary volunteer wage wages
wait walk want wanted wants was watch way ways we weakness weaknesses web website websites wednesday week weekday weekdays
weekend weekends weekly weeks welcome well went were west what whatever when whenever where whereas whether which while who
whole whom whose why wide wife will willing willingly willingness wish with within witness woman women word words work worked
worker workers workflow working workload workplace works workshop world worldwide worth would write writing written wrong year
disqualify disqualified disqualification disconnect discontinue discontinued disagree disapprove inactive incomplete incorrect
independent independently informal invalid irregular irrelevant illegal inaccurate indirect insecure unemployed unpaid unfinished unlimited unrelated
linkedin timings maharashtra karnataka unusual unlawful undisclosed undersigned uninterrupted misconduct unknown nonprofit exp ctc lpa lakh lakhs inr usd eur gbp aadhaar pan uan gpa cgpa ssc hsc btech mtech bca mca mba phd nda ats hr kyc faq pdf
doc docx sms whatsapp wifi pto wfh wfo cv url zip eir pin mx yearly years yes yesterday yet you young your yours yourself youth zero zone zones
""".split())

NEGATIONS = set("""not no never without cannot none neither nor except unable unwilling unavailable uncomfortable unfamiliar
unaware uncertain unsure ineligible excluding unqualified""".split())

# Real words that are one plausible typing slip away from a word above (computed from a 20,000-word English list).
# They are never "corrected".
REAL_WORDS = set("""
accordion accountant accounted additions advances advise alter america analyses angela applies argentine assert associates athens attendees backed
baking batter became benefited birthday bitter bone bot brasil burton butter caller cameron campos camps cannon cents challenged challenger chanting
chicks chose clint closer closes closet clustered coarse collaborator collector columbia combines commented committee committees committing comparing
competed competent competing compilation completes compute computed conditioned conductor cone conform connector considers contained containing
contend contested continues contracted contraction contrast contrasted contrasting contrasts contributor convection conversion coordinator cot
counties crate creates crested crete curse curses custer cyrus daring decade decker decoration defines demonstrates derive designers desires detection
differing disagree disagreement disappointment disapproval disciples disciplined disconnected discontent discontinued discourse discus dislike dismiss
dismissing disorder disorders displaced displacement disposition disqualification disqualified disregard dissatisfied dissent dissolution dissolve
distract distributor disused diver divers diversion diving docked documented doping dot drives economies emergence emory endure engages engineered
estimates eternal ether evolution excerpt executing exited exiting explode exploding exports extant farmer farther favourites featured fellow fever
fiance fictional filed finishes finnish flies follower followers formed franco francs fried functioned garde generates generator georgie gone gorman
got graduates granada grenade greta grunted guadalupe handed handel handing handler handles heath helene helens hiding hoisted hot hungry illegal
illegally implements inaccurate inactive inappropriate incapable incomplete incorporate incorrect incorrectly indicator indifference indifferent
indirect indirectly ineffective inexperienced informal informs insignificant institut instituto intent intentional interacting interned intersect
interviewed intricate invalid inversion invisible involuntary involves irregular irrelevant islanders iteration knot landon lasted latter leaned
leaning leasing lever liked lined linger lister litter loading lone longed looked looming loving macdonald maintains manages manly manuel margin
mariano marijuana marin marina marine mario marion marked marker marred marries marshal martial massage mater medial mentoring messing mister moaning
modes mor moths mourning multiplied muster mutter naive nat necessity newer nod nodes noir non nonprofit nonsense nope nora nord norm nos nose notion
nov npr nur nut officers operates outlines paced paces packed packet paints pairs parsons partnered passes patent patents performer performers
persisted persona pissed planner pointe por posed posing positioned poster pot potion practiced practised precedence precedent precious prediction
prepares presiding principals proceeded proceeding procession processor processors producers professions programmed projected promise promises
promoter promoters promotes prompted protector protest protested provence providers purdue purse qualifier qualifiers qualities quartet questioned
quiet raging rally reassigned receiver receivers receives recognizes recommends recruited redesigned referenced regain registers registrar reign
reigned reilly relates relaxation religions repeating repetition reporters represents resin responded responsive revelation revelations reviewer
reviewers rot rulers salvatore saying schedules screaming seduction seeing seeming serra serves serviced severn shaded shafts shares shirts shoving
sighed sitting skulls smoothing socialist sourced specializes specified specifies sprang sprint sprung staged stages staging stared stares staring
starred starring starter stating stats statue stayed steam stores storey strand strangely strategies streak string strung studios subjected supporter
supporters tanks tasted tasting texted thinks thorough tiles titled tone tor tradition trail trainee trainer traveler travelers traveller trough
unaffected unchanged unclear uncomfortably uncommon uncover undergoes underwood undeveloped undisclosed unemployed unemployment unexpected unfinished
unhappy universite unknown unlikely unlimited unmarried unnamed unnecessary unofficial unreasonable unrelated unreliable unsigned unspoken
unsuccessful unsuccessfully unsuitable unusual unusually unwanted usable valued vents verity walls weakly widows willis
forename forenames rotation rotations salaried certifies certificated qualifies quantify relocates interviewers collage fiend summaries contacting educations tester testers carer carers
rewarding rewarded awarding importing pasted preset action window decode struct reuse reused loader loaders masking dynamic dynamics filler parens arrange arranged verifies performant informative multiplier separator checker exporting
planting plating scraping scrapping baring barring staring starring hoping hopping planed scared scarred caring carting casting coasting costing hosting posting pasting tasting testing resting nesting besting wresting
driven riven given waiver waver wavier relief belief relive believe deceive decent descent dissent recent resent present prevent percent accent ascent access excess except accept expect aspect respect inspect suspect
adapt adopt adept affect effect allusion illusion elicit illicit eminent imminent moral morale personal personnel principal principle stationary stationery council counsel compliment complement
desert dessert device devise advice advise loose lose losing loosing quite quiet quit thorough through though thought tough trail trial united untied casual causal conserve converse martial marital
preform perform form from sever server serve severe severs reverse reserve revere sacred scared angel angle dairy diary bread beard broad board aboard abroad
""".split())

MISSPELLED = {
    "teh": "the", "adn": "and", "yuo": "you", "yuor": "your", "yoru": "your", "wiht": "with", "waht": "what", "mnay": "many", "hav": "have",
    "nmae": "name", "wrok": "work", "expr": "experience", "expeience": "experience", "recieve": "receive",
    "acheive": "achieve", "beleive": "believe", "definately": "definitely", "seperate": "separate", "adress": "address",
    "occured": "occurred", "lisence": "license", "liscense": "license", "sallary": "salary", "salery": "salary",
    "linkdin": "linkedin", "linkden": "linkedin", "linkedln": "linkedin", "yeers": "years", "yeer": "year", "hve": "have", "totl": "total", "totel": "total", "emial": "email", "phoen": "phone", "adhar": "aadhaar", "aadhar": "aadhaar",
    "yaer": "year", "yaers": "years", "yeras": "years", "yera": "year", "skil": "skill", "skils": "skills",
    "qulification": "qualification", "priviously": "previously", "curent": "current", "currrent": "current",
    "meny": "many", "nite": "night", "oldr": "older", "yeas": "years", "licens": "license", "salution": "salutation",
}
BRITISH = {
    "organisation": "organization", "organisations": "organizations", "organisational": "organizational",
    "authorisation": "authorization", "authorise": "authorize", "authorised": "authorized", "licence": "license",
    "licences": "licenses", "programme": "program", "programmes": "programs", "favourite": "favorite", "centre": "center",
    "centres": "centers", "labour": "labor", "behaviour": "behavior", "specialisation": "specialization",
    "specialised": "specialized", "specialise": "specialize", "recognise": "recognize", "recognised": "recognized",
    "summarise": "summarize", "utilise": "utilize", "virtualisation": "virtualization", "judgement": "judgment",
    "travelling": "traveling", "travelled": "traveled", "optimisation": "optimization", "optimise": "optimize",
    "containerisation": "containerization", "colour": "color", "honours": "honors", "enrolment": "enrollment",
    "fulfil": "fulfill", "unauthorised": "unauthorized", "categorise": "categorize", "prioritise": "prioritize",
    "emphasise": "emphasize", "analyse": "analyze", "defence": "defense", "catalogue": "catalog",
}
# Words that may be split out of a run-together label ("noticeperiod"). No negation and no product name.
JOINABLE = set("""notice period current expected present previous company employer salary years year months experience work total
relevant date birth start joining last first full name phone mobile number email address postal code city location country
state job title reason leaving working days day highest education qualification graduation passing cover letter how many of do
you have your are is what the willing relocate preferred available availability in to with for degree university""".split())

# Short names whose neighbours are different things. Neither side is ever changed into the other.
SKILLS = set("""
java|javascript|typescript|python|ruby|rust|go|golang|scala|kotlin|swift|perl|php|bash|shell|powershell|groovy|julia|matlab|r|c
c++|c#|.net|asp.net|vb.net|f#|objective-c|cobol|fortran|abap|apex|haskell|elixir|erlang|clojure|lua|dart|sql|pl/sql|t-sql|nosql
html|css|sass|less|react|react.js|redux|next.js|nuxt.js|angular|angularjs|vue|vue.js|svelte|node.js|nodejs|express|express.js
jquery|bootstrap|tailwind|flutter|django|flask|fastapi|spring|spring boot|springboot|hibernate|laravel|symfony|rails
ruby on rails|graphql|grpc|rest|rest api|rest apis|soap|api|apis|microservices|microservice|webpack|vite
aws|azure|gcp|gcc|google cloud|google cloud platform|amazon web services|microsoft azure|oracle cloud|oci|ibm cloud|heroku
openstack|digitalocean|ec2|s3|rds|vpc|iam|lambda|ecs|eks|aks|gke|fargate|cloudformation|cloudwatch|cloudfront|route 53|dynamodb
redshift|sagemaker|bedrock|athena|glue|kinesis|sqs|sns|azure devops|azure ad|entra id|cosmos db|bigquery|pub/sub
docker|kubernetes|k8s|openshift|podman|helm|istio|linkerd|argocd|argo cd|flux|containerd|rancher|nomad|consul|vault|terraform
opentofu|terragrunt|pulumi|ansible|puppet|chef|saltstack|packer|vagrant|crossplane|bicep
jenkins|gitlab|gitlab ci|github|github actions|bitbucket|circleci|travis ci|teamcity|bamboo|spinnaker|tekton|git|svn|maven
gradle|npm|nexus|artifactory|sonarqube|ci/cd|devops|devsecops|gitops|finops|sre|site reliability engineering|iac
infrastructure as code|prometheus|grafana|loki|elk|elasticsearch|logstash|kibana|opensearch|splunk|datadog|new relic
dynatrace|appdynamics|nagios|zabbix|pagerduty|opentelemetry|jaeger|fluentd
linux|unix|ubuntu|debian|centos|rhel|red hat|windows|windows server|macos|vmware|vsphere|esxi|hyper-v|kvm|qemu/kvm|qemu
active directory|powerbi|power bi|tableau|looker|qlik|excel|sharepoint|m365|microsoft 365|office 365|exchange
mysql|mariadb|postgresql|postgres|mssql|sql server|oracle|sqlite|mongodb|cassandra|redis|memcached|neo4j|couchbase|db2
snowflake|databricks|spark|apache spark|pyspark|hadoop|hive|kafka|apache kafka|flink|airflow|apache airflow|dbt|rabbitmq
activemq|nifi|informatica|talend|etl|data engineering|data science|data analysis
machine learning|deep learning|ai|artificial intelligence|generative ai|llm|nlp|computer vision|tensorflow|pytorch|keras
scikit-learn|pandas|numpy|opencv|langchain|mlops
sap|sas|sap hana|s/4hana|salesforce|servicenow|jira|confluence|workday|peoplesoft|dynamics 365|netsuite|zendesk
agile|scrum|kanban|itil|prince2|pmp|waterfall
selenium|cypress|playwright|junit|testng|jest|mocha|cucumber|postman|jmeter|appium|qa|test automation
nginx|apache|tomcat|iis|haproxy|traefik|kong|cloudflare|akamai|tcp/ip|dns|dhcp|vpn|bgp|ospf|cisco
palo alto|fortinet|networking|network security|cybersecurity|cloud security|siem|soc|iso 27001
ceph|juju|maas|autocad|figma|photoshop|saas|paas|iaas|blockchain|iot|android|ios|react native|unity
project management|product management|accounting|sales|marketing|customer service|customer support|software development
software engineering|web development|cloud|cloud computing|cloud operations|system administration|virtualization
""".replace("\n", "|").strip("|").split("|"))

# ------------------------------------------------------------------------------------------------ other languages
LANGUAGES = ("de", "fr", "es", "pt", "it", "nl", "pl", "hi", "hi-Latn")

MACROS = {
    "de": {"have": "(haben sie|hast du|verfügen sie über|verfügst du über|besitzen sie|besitzt du)", "your": "(ihr|ihre|ihren|ihrem|ihrer|dein|deine|deinen|deiner)",
           "what": "(wie lautet|was ist|wie ist|wie hoch ist|nennen sie [uns]|bitte nennen sie [uns]|bitte geben sie|geben sie [bitte]) [@your|die|der|das]",
           "ready": "(sind sie|bist du|wären sie|wärst du) (bereit|gewillt)", "exp": "(erfahrung|erfahrungen|berufserfahrung|praxiserfahrung|praktische erfahrung|praktische erfahrungen)",
           "in": "(mit|in|im bereich|im umgang mit|im|bei|mit der|mit dem|in der)"},
    "fr": {"have": "(avez vous|as tu|possedez vous|disposez vous de|disposez vous d)", "your": "(votre|vos|ton|ta|tes)",
           "what": "(quel est|quelle est|quels sont|quelles sont|indiquez|veuillez indiquer|merci d indiquer|precisez) [@your]",
           "ready": "(etes vous|seriez vous|es tu) (pret|prete|pret e|dispose|disposee|dispose e) (a|a vous|a te)", "exp": "(experience|experiences|experience professionnelle|experience pratique)",
           "in": "(avec|en|dans|sur|dans le domaine de|en matiere de)"},
    "es": {"have": "(tiene|tienes|cuenta con|cuentas con|posee|dispone de|dispones de) [usted]", "your": "(su|tu|sus|tus)",
           "what": "(cual es|cuales son|indique|indica|por favor indique|escriba) [@your]",
           "ready": "(esta|estas|estaria|estarias) [usted] (dispuesto|dispuesta|dispuesto a) [a]", "exp": "(experiencia|experiencia laboral|experiencia profesional|experiencia practica)",
           "in": "(con|en|usando|trabajando con|en el uso de)"},
    "pt": {"have": "(tem|voce tem|possui|voce possui|tens|dispoe de)", "your": "(seu|sua|seus|suas|o seu|a sua|teu|tua)",
           "what": "(qual e|quais sao|qual|informe|indique|por favor informe) [@your]",
           "ready": "(esta|voce esta|estaria|voce estaria) (disposto|disposta|disposto a|disponivel para) [a]", "exp": "(experiencia|experiencia profissional|experiencia de trabalho|experiencia pratica)",
           "in": "(com|em|no|na|usando|trabalhando com)"},
    "it": {"have": "(ha|hai|possiede|possiedi|dispone di|disponi di)", "your": "(il suo|la sua|il tuo|la tua|suo|sua|tuo|tua|i tuoi|i suoi)",
           "what": "(qual e|quali sono|indichi|indica|indicare|inserisci) [@your]",
           "ready": "(e|sei|sarebbe|saresti) (disposto|disposta|disposto a|disponibile) (a|ad) [a]", "exp": "(esperienza|esperienza lavorativa|esperienza professionale|esperienza pratica)",
           "in": "(con|in|nell uso di|nell utilizzo di|nel campo di)"},
    "nl": {"have": "(heeft u|heb je|heb jij|beschikt u over|beschik je over)", "your": "(uw|je|jouw)",
           "what": "(wat is|wat zijn|vermeld|geef|noem) [@your]",
           "ready": "(bent u|ben je|ben jij|zou je|zou u) (bereid|bereid om)", "exp": "(ervaring|werkervaring|praktijkervaring|professionele ervaring)",
           "in": "(met|in|op het gebied van|in het werken met)"},
    "pl": {"have": "(czy masz|czy posiadasz|czy ma pan pani|czy posiada pan pani|czy ma pan|czy ma pani|posiadasz|masz)", "your": "(twoj|twoja|twoje|pana pani|pani pana|swoj|swoje)",
           "what": "(jaki jest|jaka jest|jakie jest|jakie sa|podaj|prosze podac|prosimy o podanie|wpisz) [@your]",
           "ready": "(czy jestes|czy jest pan pani|jestes) (gotowy|gotowa|gotow|gotow gotowa|gotowy gotowa|gotowy a|sklonny|chetny|w stanie|otwarty|otwarta)", "exp": "(doswiadczenie|doswiadczenia|doswiadczenie zawodowe|doswiadczenia zawodowego|praktyczne doswiadczenie)",
           "in": "(z|w|ze|we|w pracy z|w zakresie|w obszarze|w korzystaniu z)"},
    "hi": {"have": "", "your": "(आपका|आपकी|आपके|अपना|अपनी)", "what": "@your", "ready": "", "exp": "(अनुभव|कार्य अनुभव|काम का अनुभव)", "in": "(में|का|के साथ|पर|में काम का)"},
    "hi-Latn": {"have": "", "your": "(aapka|apka|aapki|apki|aapke|apke|apna|apni|tumhara)", "what": "@your", "ready": "",
                "exp": "(experience|anubhav|exp|work experience|kaam ka experience)", "in": "(mein|me|main|ka|ki|ke saath|ke sath|pe|par|mai)"},
}

PHRASES = """
= Full name
de: [@what] (vollständiger name|vor und nachname|vollständigen namen|vor und zuname|name vorname|name und vorname)
fr: [@what] (nom complet|nom et prenom|prenom et nom|noms et prenoms|nom prenom|prenom nom)
es: [@what] (nombre completo|nombre y apellidos|nombre y apellido|nombres y apellidos)
pt: [@what] (nome completo|nome e sobrenome)
it: [@what] (nome completo|nome e cognome|cognome e nome)
nl: [@what] (volledige naam|voor en achternaam|naam en voornaam)
pl: [@what] (imie i nazwisko|nazwisko i imie|pelne imie i nazwisko)
hi: [@your] (पूरा नाम|नाम) [क्या है]
hi-Latn: [@your] (poora naam|pura naam|full name) [kya hai]; @your naam [kya hai]
= First name
de: [@what] (vorname|vornamen)
fr: [@what] (prenom|prenoms)
es: [@what] (nombres|primer nombre)
pt: [@what] (primeiro nome)
it: [@what] (nome di battesimo)
nl: [@what] (voornaam)
pl: [@what] (imie)
hi: [@your] (पहला नाम|प्रथम नाम) [क्या है]
= Last name
de: [@what] (nachname|familienname|nachnamen|zuname)
fr: [@what] (nom de famille|patronyme)
es: [@what] (apellido|apellidos)
pt: [@what] (sobrenome|ultimo nome)
it: [@what] (cognome)
nl: [@what] (achternaam|familienaam)
pl: [@what] (nazwisko)
hi: [@your] (उपनाम|अंतिम नाम|कुलनाम) [क्या है]
= Email address
de: [@what] (e mail|e mail adresse|email adresse|mailadresse|emailadresse)
fr: [@what] (adresse e mail|adresse email|adresse mail|adresse electronique|courriel|adresse courriel|e mail)
es: [@what] (correo electronico|correo|direccion de correo electronico|e mail)
pt: [@what] (endereco de e mail|endereco de email|e mail|correio eletronico)
it: [@what] (indirizzo e mail|indirizzo email|posta elettronica|indirizzo di posta elettronica|e mail)
nl: [@what] (e mailadres|emailadres|e mail adres|e mail)
pl: [@what] (adres e mail|adres email|adres poczty elektronicznej|e mail)
hi: [@your] (ईमेल|ईमेल पता|ई मेल|ई मेल पता) [क्या है]
= Phone number
de: [@what] (telefonnummer|telefon|handynummer|mobilnummer|handy|mobiltelefon|rufnummer|mobiltelefonnummer)
fr: [@what] (numero de telephone|telephone|telephone portable|numero de portable|telephone mobile|numero de telephone portable|numero de mobile)
es: [@what] (numero de telefono|telefono|telefono movil|numero de movil|celular|numero de celular|telefono celular|movil)
pt: [@what] (numero de telefone|telefone|celular|telemovel|numero de celular|telefone celular|numero de telemovel)
it: [@what] (numero di telefono|telefono|cellulare|numero di cellulare|telefono cellulare)
nl: [@what] (telefoonnummer|telefoon|mobiel nummer|mobiel|mobiele nummer|gsm nummer)
pl: [@what] (numer telefonu|telefon|nr telefonu|telefon komorkowy|numer telefonu komorkowego|telefon kontaktowy)
hi: [@your] (फोन नंबर|मोबाइल नंबर|फोन|मोबाइल|दूरभाष|संपर्क नंबर) [क्या है]
hi-Latn: @your (phone number|mobile number|contact number) [kya hai]
= Address
de: [@what] (adresse|anschrift|postanschrift|wohnadresse)
fr: [@what] (adresse|adresse postale|adresse complete)
es: [@what] (direccion|domicilio|direccion postal)
pt: [@what] (endereco|morada|endereco completo)
it: [@what] (indirizzo|indirizzo postale)
nl: [@what] (adres|postadres)
pl: [@what] (adres|adres zamieszkania|adres korespondencyjny)
hi: [@your] (पता|पूरा पता) [क्या है]
= City
de: [@what] (stadt|ort|wohnort)
fr: [@what] (ville|ville de residence)
es: [@what] (ciudad|ciudad de residencia|localidad)
pt: [@what] (cidade|localidade)
it: [@what] (citta|citta di residenza)
nl: [@what] (stad|plaats|woonplaats)
pl: [@what] (miasto|miejscowosc)
hi: [@your] (शहर) [क्या है|कौन सा है]
= Country
de: [@what] (land|staat|heimatland)
fr: [@what] (pays)
es: [@what] (pais)
pt: [@what] (pais)
it: [@what] (paese|nazione)
nl: [@what] (land)
pl: [@what] (kraj|panstwo)
hi: [@your] (देश) [क्या है|कौन सा है]
= Country of residence
de: [@what] (wohnsitzland|land des wohnsitzes)
fr: [@what] (pays de residence); [@what] pays de residence (actuel|actuelle)
es: [@what] (pais de residencia)
pt: [@what] (pais de residencia)
it: [@what] (paese di residenza)
nl: [@what] (land van verblijf|woonland)
pl: [@what] (kraj zamieszkania)
hi: [@your] (निवास का देश) [क्या है]
= Postal code
de: [@what] (postleitzahl|plz)
fr: [@what] (code postal)
es: [@what] (codigo postal)
pt: [@what] (codigo postal|cep)
it: [@what] (codice postale|cap)
nl: [@what] (postcode)
pl: [@what] (kod pocztowy)
hi: [@your] (पिन कोड|पिनकोड|डाक कोड) [क्या है]
= Date of birth
de: [@what] (geburtsdatum)
fr: [@what] (date de naissance)
es: [@what] (fecha de nacimiento)
pt: [@what] (data de nascimento)
it: [@what] (data di nascita)
nl: [@what] (geboortedatum)
pl: [@what] (data urodzenia)
hi: [@your] (जन्म तिथि|जन्मतिथि|जन्म तारीख) [क्या है]
= Nationality
de: [@what] (nationalität|staatsangehörigkeit)
fr: [@what] (nationalite)
es: [@what] (nacionalidad)
pt: [@what] (nacionalidade)
it: [@what] (nazionalita)
nl: [@what] (nationaliteit)
hi: [@your] (राष्ट्रीयता) [क्या है]
= Citizenship
fr: [@what] (citoyennete)
es: [@what] (ciudadania)
pt: [@what] (cidadania)
it: [@what] (cittadinanza)
pl: [@what] (obywatelstwo)
hi: [@your] (नागरिकता) [क्या है]
= Gender
de: [@what] (geschlecht)
fr: [@what] (sexe|genre)
es: [@what] (sexo|genero)
pt: [@what] (sexo|genero)
it: [@what] (sesso|genere)
nl: [@what] (geslacht)
pl: [@what] (plec)
hi: [@your] (लिंग) [क्या है]
= Salutation
de: [@what] (anrede)
fr: [@what] (civilite)
es: [@what] (tratamiento)
pt: [@what] (forma de tratamento)
it: [@what] (appellativo)
nl: [@what] (aanhef)
pl: [@what] (zwrot grzecznosciowy); [@what] forma grzecznosciowa
= Resume
de: [bitte] (lebenslauf|lebenslauf hochladen|ihr lebenslauf|dein lebenslauf|laden sie ihren lebenslauf hoch)
fr: (cv|votre cv|joindre votre cv|ajouter votre cv|telecharger votre cv|curriculum vitae|joindre un cv)
es: (curriculum|subir curriculum|adjuntar curriculum|curriculum vitae|hoja de vida|adjunte su curriculum|adjunta tu cv)
pt: (curriculo|anexar curriculo|enviar curriculo|curriculum vitae|anexe seu curriculo)
it: (carica il tuo cv|allega il cv|curriculum vitae|carica curriculum|allega cv)
nl: (upload je cv|voeg je cv toe|curriculum vitae|upload uw cv|cv uploaden)
pl: (zalacz cv|wgraj cv|dodaj cv|zyciorys|przeslij cv)
hi: [@your] (बायोडाटा|रिज्यूमे|रिज्यूमे अपलोड करें)
= Cover letter
de: (anschreiben|motivationsschreiben|bewerbungsschreiben)
fr: (lettre de motivation|votre lettre de motivation)
es: (carta de presentacion|carta de motivacion)
pt: (carta de apresentacao|carta de motivacao)
it: (lettera di presentazione|lettera motivazionale)
nl: (motivatiebrief|sollicitatiebrief)
pl: (list motywacyjny)
hi: (कवर लेटर|आवरण पत्र)
= Skills
de: [@what] (kenntnisse|fähigkeiten|kompetenzen)
fr: [@what] (competences)
es: [@what] (habilidades|competencias)
pt: [@what] (habilidades|competencias)
it: [@what] (competenze)
nl: [@what] (vaardigheden)
pl: [@what] (umiejetnosci)
hi: [@your] (कौशल) [क्या है]
= Languages
de: [@what] (sprachen|sprachkenntnisse); welche sprachen (sprechen sie|sprichst du)
fr: [@what] (langues|langues parlees); quelles langues parlez vous
es: [@what] (idiomas); que idiomas (habla|hablas)
pt: [@what] (idiomas|linguas); quais idiomas voce fala
it: [@what] (lingue|lingue parlate); quali lingue (parla|parli)
nl: [@what] (talen|talenkennis); welke talen (spreekt u|spreek je)
pl: [@what] (jezyki|znajomosc jezykow); jakie jezyki znasz
hi: [@your] (भाषाएं); आप कौन सी भाषाएं बोलते हैं
= Current company
de: [@what] (aktueller arbeitgeber|derzeitiger arbeitgeber|aktuelles unternehmen|aktueller arbeitgebers)
fr: [@what] (employeur actuel|entreprise actuelle|societe actuelle)
es: [@what] (empresa actual|empleador actual)
pt: [@what] (empresa atual|empregador atual)
it: [@what] (azienda attuale|datore di lavoro attuale|attuale datore di lavoro)
nl: [@what] (huidige werkgever|huidig bedrijf)
pl: [@what] (obecny pracodawca|aktualny pracodawca|obecna firma|aktualna firma)
hi: [@your] (वर्तमान कंपनी|वर्तमान नियोक्ता) [का नाम] [क्या है]
hi-Latn: @your current (company|employer) [ka naam] [kya|kaun si|kaunsi] [hai]
= Current job title
de: [@what] (aktuelle position|aktuelle stelle|derzeitige position|aktuelle berufsbezeichnung)
fr: [@what] (poste actuel|fonction actuelle)
es: [@what] (puesto actual|cargo actual)
pt: [@what] (cargo atual)
it: [@what] (posizione attuale|ruolo attuale)
nl: [@what] (huidige functie|huidige functietitel)
pl: [@what] (obecne stanowisko|aktualne stanowisko)
hi: [@your] (वर्तमान पद) [क्या है]
= Current location
de: [@what] (aktueller standort|aktueller wohnort|derzeitiger wohnort); wo (wohnen sie|wohnst du|leben sie|lebst du) (derzeit|aktuell|zurzeit|momentan)
fr: [@what] (lieu de residence actuel|localisation actuelle); ou (habitez vous|residez vous|vivez vous) (actuellement|en ce moment)
es: [@what] (ubicacion actual|lugar de residencia actual); donde (vive|vives|reside|resides) (actualmente|ahora)
pt: [@what] (localizacao atual|localizacao actual); onde voce (mora|reside|vive) (atualmente|hoje|agora)
it: [@what] (posizione geografica attuale|residenza attuale); dove (vive|vivi|risiede|risiedi) (attualmente|ora)
nl: [@what] (huidige locatie|huidige woonplaats); waar (woont u|woon je) (momenteel|nu|op dit moment)
pl: [@what] (obecna lokalizacja|aktualna lokalizacja|obecne miejsce zamieszkania|aktualne miejsce zamieszkania); gdzie (obecnie|aktualnie) mieszkasz
hi: [@your] (वर्तमान स्थान|वर्तमान पता शहर) [क्या है]; आप (अभी|वर्तमान में) कहां रहते हैं
hi-Latn: @your current location [kya|kahan] [hai]; (aap|tum) (abhi|currently|filhaal) kahan (rehte|rahte|rehti) (hain|ho|hai)
= Current city
de: [@what] (aktueller wohnort stadt|aktuelle stadt|derzeitige stadt|wohnort aktuell)
fr: [@what] (ville actuelle|ville de residence actuelle|ville actuelle de residence)
es: [@what] (ciudad actual|ciudad de residencia actual|ciudad actual de residencia)
pt: [@what] (cidade atual|cidade actual|cidade de residencia atual|cidade onde mora atualmente)
it: [@what] (citta attuale|citta di residenza attuale)
nl: [@what] (huidige stad|huidige woonplaats stad)
pl: [@what] (aktualne miasto|obecne miasto) [zamieszkania]
hi: [@your] वर्तमान शहर [क्या है|कौन सा है]
hi-Latn: @your current city [kya|kaunsi] [hai]
= In which city do you currently live?
de: in welcher stadt (wohnen sie|wohnst du|leben sie|lebst du) (derzeit|aktuell|zurzeit|momentan)
fr: dans quelle ville (habitez vous|residez vous|vivez vous) actuellement
es: en que ciudad (vive|vives|reside|resides) [usted] actualmente
pt: em que cidade [voce] (mora|reside|vive) atualmente
it: in quale citta (vive|vivi|abita|abiti|risiede|risiedi) attualmente
nl: in welke stad (woont u|woon je) (momenteel|nu)
pl: w (jakim|ktorym) miescie (obecnie|aktualnie) mieszkasz
hi: आप (अभी|वर्तमान में) किस शहर में रहते हैं
hi-Latn: (aap|tum) (abhi|currently|filhaal) (kis|kaunsi|kaun si) (city|shahar|sheher) (me|mein) (rehte|rahte|rehti) (hain|ho|hai)
= Notice period
de: [@what] (kündigungsfrist|aktuelle kündigungsfrist); (wie lange|wie lang) ist @your [aktuelle] kündigungsfrist; welche kündigungsfrist haben sie
fr: [@what] (preavis|duree de preavis|periode de preavis|delai de preavis|duree du preavis|duree de votre preavis)
es: [@what] (preaviso|periodo de preaviso|plazo de preaviso|tiempo de preaviso)
pt: [@what] (aviso previo|periodo de aviso previo|prazo de aviso previo|tempo de aviso previo)
it: [@what] (preavviso|periodo di preavviso)
nl: [@what] (opzegtermijn|huidige opzegtermijn); hoe lang is @your opzegtermijn
pl: [@what] (okres wypowiedzenia|aktualny okres wypowiedzenia); jaki masz okres wypowiedzenia; ile wynosi @your okres wypowiedzenia
hi: [@your] (नोटिस अवधि|नोटिस पीरियड|सूचना अवधि) [क्या है|कितना है|कितनी है|कितने दिन का है]
hi-Latn: @your [current] notice period [kya|kitna] [hai]; notice period (kya|kitna) hai
= Notice period in days
de: [@what] (kündigungsfrist|aktuelle kündigungsfrist) (in tagen|tage); wie viele tage beträgt @your kündigungsfrist
fr: [@what] (preavis|duree de preavis|periode de preavis|delai de preavis|duree de votre preavis) (en jours|jours); (combien de jours de preavis|nombre de jours de preavis) [@have]
es: [@what] (preaviso|periodo de preaviso|plazo de preaviso|tiempo de preaviso) (en dias|dias); (dias de preaviso|cuantos dias de preaviso [@have])
pt: [@what] (aviso previo|periodo de aviso previo|prazo de aviso previo|tempo de aviso previo) (em dias|dias); (dias de aviso previo|quantos dias de aviso previo [@have])
it: [@what] (preavviso|periodo di preavviso) (in giorni|giorni); (giorni di preavviso|quanti giorni di preavviso [@have])
nl: [@what] (opzegtermijn|huidige opzegtermijn) (in dagen|dagen); hoeveel dagen opzegtermijn @have
pl: [@what] (okres wypowiedzenia|aktualny okres wypowiedzenia|dlugosc okresu wypowiedzenia) w dniach; ile dni [wynosi|trwa] @your okres wypowiedzenia
hi: [@your] (नोटिस अवधि|नोटिस पीरियड|सूचना अवधि) (दिनों में|कितने दिन की है|कितने दिनों की है|कितने दिन का है|कितने दिनों का है)
hi-Latn: @your [current] notice period (kitne din|kitne dino|kitne dinon|kitne days) (ka|ki) (hai|h); notice period (kitne din|kitne dino|kitne days) (ka|ki) (hai|h); [@your] notice period (kitna|kitne) (hai|h) (days|din|dino) (me|mein|main)
= Notice period in months
de: [@what] (kündigungsfrist|aktuelle kündigungsfrist) in monaten
fr: [@what] (preavis|duree de preavis|periode de preavis|delai de preavis) en mois
es: [@what] (preaviso|periodo de preaviso|plazo de preaviso) en meses
pt: [@what] (aviso previo|periodo de aviso previo|prazo de aviso previo) em meses
it: [@what] (preavviso|periodo di preavviso) in mesi
nl: [@what] (opzegtermijn|huidige opzegtermijn) in maanden
pl: [@what] (okres wypowiedzenia|aktualny okres wypowiedzenia) w miesiacach
= Last working day
de: [@what] (letzter arbeitstag|letzten arbeitstag)
fr: [@what] (dernier jour de travail|dernier jour travaille)
es: [@what] (ultimo dia de trabajo|ultimo dia laborable)
pt: [@what] (ultimo dia de trabalho|ultimo dia util)
it: [@what] (ultimo giorno di lavoro|ultimo giorno lavorativo)
nl: [@what] (laatste werkdag)
pl: [@what] (ostatni dzien pracy)
hi-Latn: [@your] last working day [kya|kab] [hai]
= Graduation year
de: [@what] (abschlussjahr|jahr des abschlusses|studienabschlussjahr); in welchem jahr (haben sie|hast du) (ihr|dein) studium abgeschlossen
fr: [@what] (annee d obtention du diplome|annee de diplome|annee de fin d etudes); en quelle annee avez vous obtenu votre diplome
es: [@what] (ano de graduacion|ano de egreso|ano de titulacion); en que ano (se graduo|te graduaste)
pt: [@what] (ano de formatura|ano de graduacao|ano de conclusao da graduacao); em que ano [voce] (se formou|concluiu a graduacao)
it: [@what] (anno di laurea|anno di conseguimento della laurea); in che anno (si e laureato|ti sei laureato|si e laureata|ti sei laureata)
nl: [@what] (afstudeerjaar|jaar van afstuderen); in welk jaar (bent u|ben je) afgestudeerd
pl: [@what] (rok ukonczenia studiow|rok ukonczenia uczelni); w ktorym roku (ukonczyles|ukonczylas|ukonczyl a pan pani) studia
hi: [@your] (स्नातक वर्ष|स्नातक का वर्ष|उत्तीर्ण वर्ष) [क्या है]
hi-Latn: (aapne|apne|tumne) graduation (kis|kaunse|konse) (saal|sal|year) (me|mein|main) (complete kiya|complete ki|pura kiya|khatam kiya|kiya|ki) [hai|tha]
= Name of the university
de: [@what] (name der hochschule|name der universität|name ihrer hochschule|name ihrer universität|hochschule|universität)
fr: [@what] (nom de l universite|nom de votre universite|nom de l etablissement d enseignement superieur|universite)
es: [@what] (nombre de la universidad|nombre de su universidad|nombre de tu universidad|universidad)
pt: [@what] (nome da universidade|nome da sua universidade|nome da faculdade|universidade|faculdade)
it: [@what] (nome dell universita|nome dell ateneo|universita)
nl: [@what] (naam van de universiteit|naam van uw universiteit|naam van je universiteit|universiteit)
pl: [@what] (nazwa uczelni|nazwa uczelni wyzszej|nazwa uniwersytetu|uczelnia)
hi: [@your] (विश्वविद्यालय का नाम|विश्वविद्यालय) [क्या है]
= Do you have a valid passport?
de: @have einen (gültigen reisepass|gültigen pass)
fr: @have un passeport (valide|en cours de validite)
es: @have [un] pasaporte (valido|vigente)
pt: @have [um] passaporte valido
it: @have [un] passaporto valido
nl: @have een geldig paspoort
pl: (czy masz|czy posiadasz|czy ma pan pani|czy posiada pan pani) wazny paszport
hi: क्या आपके पास (वैध पासपोर्ट|मान्य पासपोर्ट) है
hi-Latn: [kya] (aapke|apke) (paas|pas) valid passport (hai|h) [kya|kia|ya nahi]
= Current CTC{pay}
hi-Latn: @your current ctc [kya|kitna|kitni] [hai|h] [{pay}]
= Expected CTC{pay}
hi-Latn: @your expected ctc [kya|kitna|kitni] [hai|h] [{pay}]
= Earliest start date
de: [@what] (frühestmögliches eintrittsdatum|frühester eintrittstermin|frühestmöglicher eintrittstermin|eintrittsdatum|möglicher eintrittstermin|verfügbar ab|frühestmögliches startdatum|frühester starttermin); (ab wann|wann) (sind sie|bist du) verfügbar; (ab wann|wann) (können sie|könnten sie|kannst du) [frühestens] (anfangen|beginnen|starten|bei uns anfangen); (ab wann|wann) wären sie verfügbar; [@what] (gewünschtes eintrittsdatum|gewünschter eintrittstermin|gewünschtes startdatum)
fr: [@what] (date de disponibilite|date de debut possible au plus tot|date de debut la plus proche possible|date de debut souhaitee|date de prise de poste|date de demarrage souhaitee|date de disponibilite la plus proche); quand (pouvez vous|pourriez vous|peux tu) (commencer|demarrer|debuter); (a partir de quand|quand) (etes vous|seriez vous) disponible; date de debut au plus tot
es: [@what] (fecha de incorporacion|fecha de disponibilidad|fecha de inicio disponible|fecha mas temprana de inicio); (cuando|desde cuando) (podria|podrias|puede|puedes) (empezar|comenzar|incorporarse|incorporarte|iniciar); cuando estaria[s] disponible para (empezar|comenzar); [@what] (fecha de incorporacion|fecha de inicio) mas temprana [posible]
pt: [@what] (data de disponibilidade|data de inicio disponivel|data mais proxima de inicio); (quando|a partir de quando) [voce] (pode|poderia) (comecar|iniciar); quando voce estaria disponivel para (comecar|iniciar); [@what] data de inicio mais proxima [possivel]
it: [@what] (data di disponibilita|data di inizio disponibile|prima data di inizio disponibile|prima data di inizio possibile|prima data utile di inizio); (quando|da quando) (potrebbe|potresti|puo|puoi) (iniziare|cominciare)
nl: [@what] (vroegst mogelijke startdatum|beschikbaar vanaf|mogelijke startdatum|vroegste startdatum|gewenste startdatum); (wanneer|per wanneer|vanaf wanneer) (kunt u|kun je|kan je) (beginnen|starten); (per wanneer|wanneer|vanaf wanneer) (bent u|ben je) beschikbaar
pl: [@what] (dostepnosc od|data rozpoczecia pracy|najwczesniejsza data rozpoczecia|mozliwa data rozpoczecia pracy|dostepny od|najwczesniejszy termin rozpoczecia pracy); (kiedy|od kiedy) (mozesz|moglbys|moglabys|moze pan pani) (zaczac|rozpoczac) [prace]; od kiedy (jestes|bylbys|bylabys) (dostepny|dostepna|dyspozycyjny); [@what] najwczesniejsza mozliwa data rozpoczecia [pracy]
hi: आप कब (से शुरू|शुरू|ज्वाइन|से काम शुरू) कर सकते हैं; आप कब (शामिल|ज्वाइन) हो सकते हैं; [काम] शुरू करने की सबसे (शीघ्र|जल्दी) [संभावित] (तिथि|तारीख)
hi-Latn: (aap|tum) kab (join|start) kar (sakte|sakti|sakte) (hain|ho|hai); (aap|tum) kab se (join|start|kaam start|kaam shuru) kar (sakte|sakti) (hain|ho|hai); kab (join|start) kar (sakte|sakti) (hain|ho|hai); (aap|tum) sabse jaldi (kis date se|kab|kab se) join kar (sakte|sakti) (hain|ho|hai)
= Current salary{pay}
de: [@what] (aktuelles gehalt|derzeitiges gehalt|aktuelle vergütung) [{pay}]
fr: [@what] (salaire actuel|remuneration actuelle) [{pay}]
es: [@what] (salario actual|sueldo actual|remuneracion actual) [{pay}]
pt: [@what] (salario atual|remuneracao atual) [{pay}]
it: [@what] (stipendio attuale|retribuzione attuale) [{pay}]
nl: [@what] (huidig salaris|huidige salaris) [{pay}]
pl: [@what] (obecne wynagrodzenie|aktualne wynagrodzenie|obecne zarobki) [{pay}]
hi: [@your] (वर्तमान वेतन) [कितना है|क्या है]
hi-Latn: @your current (salary|package) [kya|kitna|kitni] [hai|h] [{pay}]
= Current salary{pay: per year}
de: [@what] (aktuelles jahresgehalt|derzeitiges jahresgehalt) [{pay}]
fr: [@what] (salaire annuel actuel) [{pay}]
es: [@what] (salario anual actual) [{pay}]
it: [@what] (ral attuale|retribuzione annua attuale) [{pay}]
= Expected salary{pay}
de: [@what] (gehaltsvorstellung|gehaltsvorstellungen|gehaltswunsch|wunschgehalt) [{pay}]; (was sind|wie sind|wie lauten) @your gehaltsvorstellungen [{pay}]
fr: [@what] (pretentions salariales|pretention salariale|attentes salariales|salaire souhaite|remuneration souhaitee|salaire attendu) [{pay}]
es: [@what] (expectativa salarial|expectativas salariales|pretension salarial|pretensiones salariales|aspiracion salarial|salario deseado|salario esperado) [{pay}]
pt: [@what] (pretensao salarial|expectativa salarial|expectativas salariais|salario pretendido|salario desejado) [{pay}]
it: [@what] (aspettative salariali|aspettativa salariale|pretese economiche|stipendio desiderato|retribuzione desiderata|aspettative economiche) [{pay}]
nl: [@what] (salarisverwachting|salarisverwachtingen|gewenst salaris|salarisindicatie|salariswens) [{pay}]
pl: [@what] (oczekiwania finansowe|oczekiwania placowe|oczekiwane wynagrodzenie|oczekiwania dotyczace wynagrodzenia) [{pay}]
hi: [@your] (अपेक्षित वेतन|वेतन अपेक्षा) [कितना है|क्या है]
hi-Latn: @your expected (salary|package) [kya|kitna|kitni] [hai|h] [{pay}]; (aap|tum) kitni salary expect (karte|karti|kar rahe) (hain|ho|hai)
= Expected salary{pay: per year}
de: [@what] (jahresgehaltsvorstellung|gewünschtes jahresgehalt|gehaltsvorstellung jährlich) [{pay}]
fr: [@what] (salaire annuel souhaite|pretentions salariales annuelles) [{pay}]
es: [@what] (salario anual deseado|expectativa salarial anual) [{pay}]
it: [@what] (ral desiderata|retribuzione annua desiderata) [{pay}]
nl: [@what] (gewenst jaarsalaris) [{pay}]
= How many years of total work experience do you have?
de: [@what] (berufserfahrung insgesamt|gesamte berufserfahrung|gesamtberufserfahrung) [in jahren|jahre]
fr: [@what] (experience totale|experience professionnelle totale) [en annees|annees]; nombre total d annees d experience [professionnelle]
es: [@what] (anos de experiencia total|anos totales de experiencia) [laboral|profesional]; [@what] (experiencia total|experiencia laboral total) [en anos|anos]; anos de experiencia [laboral|profesional] en total
pt: [@what] (total de anos de experiencia|anos totais de experiencia) [profissional]; [@what] (experiencia total|experiencia profissional total) [em anos|anos]
it: [@what] anni totali di esperienza [lavorativa|professionale]; [@what] (esperienza totale|esperienza lavorativa totale) [in anni|anni]
nl: [@what] totaal aantal (jaren|jaar) (werkervaring|ervaring); totale werkervaring [in jaren|jaren]
pl: [@what] (laczna|calkowita) liczba lat doswiadczenia [zawodowego]; (laczne|calkowite) doswiadczenie [zawodowe] [w latach]
hi: [@your] कुल (अनुभव|कार्य अनुभव) [वर्षों में]
hi-Latn: @your (total|kul) @exp (kitne|kitna) (saal|years|sal) ka hai; kul kitne (saal|years|sal) ka @exp hai; (total|kul) @exp kitna (hai|h) [years|yrs|saal]
= How many years of work experience do you have?
de: wie viele jahre [an] (berufserfahrung|arbeitserfahrung) @have; wie viel (berufserfahrung|arbeitserfahrung) in jahren @have; (jahre [an] berufserfahrung|berufserfahrung in jahren|anzahl der jahre [an] berufserfahrung)
fr: combien d annees d experience [professionnelle] @have; (annees d experience [professionnelle]|nombre d annees d experience [professionnelle])
es: cuantos anos de experiencia [laboral|profesional] @have; (anos de experiencia [laboral|profesional])
pt: quantos anos de experiencia [profissional|de trabalho] @have; (anos de experiencia [profissional])
it: quanti anni di esperienza [lavorativa|professionale] @have; (anni di esperienza [lavorativa|professionale])
nl: hoeveel jaar werkervaring @have; (jaren werkervaring|aantal jaren werkervaring)
pl: ile lat doswiadczenia [zawodowego] (masz|posiadasz|ma pan pani|posiada pan pani); (lata doswiadczenia [zawodowego]|liczba lat doswiadczenia [zawodowego])
hi: आपके पास कितने (साल|वर्ष|वर्षों) का (अनुभव|कार्य अनुभव) है; आपको कितने (साल|वर्ष|वर्षों) का (अनुभव|कार्य अनुभव) है
hi-Latn: (aapke|apke|aapko|tumhare) (paas|pas|paass) kitne (saal|years|sal) ka @exp hai; (aapko|apko) kitne (saal|years|sal) ka @exp hai; @your (total|kul) @exp kitna hai
= How many years of relevant work experience do you have?
de: wie viele jahre [an] (relevante berufserfahrung|einschlägige berufserfahrung|relevanter berufserfahrung|einschlägiger berufserfahrung) @have
fr: combien d annees d experience pertinente @have
es: cuantos anos de experiencia relevante @have
pt: quantos anos de experiencia relevante @have
it: quanti anni di esperienza rilevante @have
nl: hoeveel jaar relevante werkervaring @have
pl: ile lat (odpowiedniego|istotnego) doswiadczenia [zawodowego] (masz|posiadasz)
= How many years of experience do you have with {skills}?
de: wie viele jahre [an] @exp @have @in {skills}; wie viele jahre @have @exp @in {skills}; wie viele jahre @exp @in {skills} (haben sie|hast du|besitzen sie|bringen sie mit); (jahre @exp|jahre an @exp|@exp in jahren) @in {skills}; wie viel @exp in jahren @have @in {skills}; seit wie vielen jahren arbeiten sie @in {skills}; wie viele jahre {skills} erfahrung @have
fr: combien d annees d @exp @have @in {skills}; combien d annees @exp @have @in {skills}; (annees d @exp|nombre d annees d @exp) @in {skills}; depuis combien d annees (travaillez vous|utilisez vous) [avec] {skills}
es: cuantos anos de @exp @have @in {skills}; (anos de @exp) @in {skills}; cuantos anos @have de @exp @in {skills}; cuantos anos (lleva|llevas) (trabajando @in|usando|utilizando) {skills}; desde hace cuantos anos (trabaja @in|trabajas @in|usa|usas|utiliza|utilizas) {skills}
pt: quantos anos de @exp @have @in {skills}; (anos de @exp) @in {skills}; ha quantos anos [voce] (trabalha @in|usa|utiliza) {skills}
it: quanti anni di @exp @have @in {skills}; (anni di @exp) @in {skills}; da quanti anni (lavora @in|lavori @in|usa|usi|utilizza|utilizzi) {skills}; quanti anni di @exp (ha|hai) maturato @in {skills}
nl: hoeveel jaar @exp @have @in {skills}; (jaren @exp|aantal jaren @exp) @in {skills}; hoeveel jaar @have @exp @in {skills}
pl: ile lat @exp (masz|posiadasz|ma pan pani|posiada pan pani) @in {skills}; ile lat @exp @in {skills} (masz|posiadasz); ile masz lat @exp @in {skills}; (lata @exp|liczba lat @exp) @in {skills}; [od] ile lat (pracujesz|pracuje pan pani) @in {skills}; od ilu lat (pracujesz @in|pracuje pan pani @in|uzywasz|korzystasz z) {skills}
hi: [आपके पास|आपको] {skills} @in कितने (साल|वर्ष|वर्षों) का @exp है
hi-Latn: [aapke paas|apke paas|aapke pas|apke pas|aapko|apko|tumhare paas] {skills} @in kitne (saal|years|sal) ka @exp (hai|h); [aapke paas|apke pas|aapko|apko] {skills} @in kitna @exp (hai|h) (saal|years) me[in]; {skills} @in kitne (saal|years|sal) ka @exp (hai|h) [aapka|apka|aapko|aapke paas]; (aap|tum) {skills} (par|pe) kitne (saal|sal|years) se kaam kar (rahe|rahi) (hain|ho|hai); {skills} (pe|par|me|mein) kitne (saal|sal|years) kaam kiya (hai|h)
= Do you have experience with {skills}?
de: @have [bereits|praktische] @exp @in {skills}
fr: @have [deja] [une|de l|de la|des] @exp @in {skills}
es: @have @exp @in {skills}
pt: @have @exp @in {skills}
it: @have @exp @in {skills}
nl: @have @exp @in {skills}
pl: @have @exp @in {skills}
hi: क्या (आपके पास|आपको) {skills} @in @exp है
hi-Latn: kya (aapke paas|apke paas|aapke pas|apke pas|aapko|apko) {skills} @in @exp (hai|h); kya (aapne|apne) {skills} (pe|par|me|mein) kaam kiya (hai|h)
= Are you legally authorized to work in {country}?
de: (sind sie|bist du) [gesetzlich|rechtlich] (berechtigt|befugt) in [der|den] {country} zu arbeiten; (dürfen sie|darfst du) [rechtlich|legal] in [der|den] {country} arbeiten; (haben sie|hast du|besitzen sie|verfügen sie über) (eine|die) arbeitsberechtigung (für|in) [die|der|den] {country}
fr: etes vous [legalement] autorise[s|e|e e] a travailler (en|au|aux|dans l) {country}; (avez vous|disposez vous d) (le droit de|l autorisation de) travailler (en|au|aux|dans l) {country}
es: (esta|estas) [usted] [legalmente] autorizado[s|a] [a] [legalmente] (para|a) trabajar en [la|los] {country}
pt: [voce] esta [legalmente] autorizado[s|a] [a] [legalmente] a trabalhar (no|na|nos|em) {country}; [voce] tem autorizacao [legal] para trabalhar (no|na|nos|em) {country}
it: (e|sei) [legalmente] autorizzato[s|a] [a] [legalmente] a lavorare (in|negli|nel|nei) {country}
nl: (mag u|mag je) [legaal|wettelijk] werken in [de|het] {country}; (bent u|ben je) [wettelijk] (gerechtigd|bevoegd|gemachtigd) om in [de|het] {country} te werken
pl: czy (jestes|jest pan pani) [prawnie] (uprawniony|uprawniona|uprawniony uprawniona|uprawniony a|upowazniony) do pracy (w|na) {country}; czy (masz|posiadasz|ma pan pani|posiada pan pani) [legalne] prawo do pracy (w|na) {country}
hi: क्या आप [कानूनी रूप से] {country} में काम करने के लिए [कानूनी रूप से] (अधिकृत|पात्र) हैं
hi-Latn: kya aap {country} (me|mein) (kaam|work) karne ke liye (authorized|legally authorized|eligible) (hain|hai|ho)
= Do you have a valid work permit for {country}?
de: (haben sie|hast du|besitzen sie|verfügen sie über) eine [gültige] (arbeitserlaubnis|arbeitsgenehmigung) (für|in) [die|der|den] {country}
fr: @have un permis de travail [valide|en cours de validite] pour (la|le|l|les) {country}
es: @have [un] permiso de trabajo [valido|vigente] (para|en) [la|los] {country}
pt: @have [uma] (autorizacao|permissao|visto) de trabalho valid[a|o] (para|no|na) [o|a] {country}
it: @have [un] permesso di lavoro [valido] (per|in) [l|la|il] {country}
nl: @have een [geldige] werkvergunning voor [de|het] {country}
pl: czy (masz|posiadasz|ma pan pani|posiada pan pani) [wazne] pozwolenie na [legalna] prace (w|na) {country}
= Do you have a valid work permit?
de: (haben sie|hast du|besitzen sie|verfügen sie über) eine [gültige] (arbeitserlaubnis|arbeitsgenehmigung); gültige arbeitserlaubnis
fr: @have un permis de travail [valide|en cours de validite]
es: @have [un] permiso de trabajo [valido|vigente]
pt: @have (autorizacao|permissao) de trabalho [valida]
it: @have [un] permesso di lavoro [valido]
nl: @have een [geldige] werkvergunning
pl: czy (masz|posiadasz|ma pan pani|posiada pan pani) [wazne] pozwolenie na prace
= Will you require visa sponsorship?
de: (benötigen sie|benötigst du|brauchen sie|brauchst du) [ein] (visasponsoring|visa sponsoring|visumsponsoring|visum sponsoring|visumssponsoring)
fr: (avez vous besoin|aurez vous besoin) d un parrainage [de|pour un|pour le] visa; (avez vous besoin|aurez vous besoin) d un sponsoring [de|pour le] visa
es: (necesita|necesitas|requiere|requieres|necesitara|necesitaras|requerira) [usted] (patrocinio de visa|patrocinio de visado|patrocinio para visa|patrocinio de visas)
pt: [voce] (precisa|precisara|necessita|necessitara) de patrocinio (de|para) visto
it: (ha|hai|avra|avrai) bisogno di [una] (sponsorizzazione|sponsorship) (del visto|per il visto|visto|visa)
nl: (heeft u|heb je) [een] (visumsponsoring|visum sponsoring|visa sponsoring) nodig
pl: czy (potrzebujesz|wymagasz|bedziesz potrzebowac|bedziesz wymagac|potrzebuje pan pani) sponsorowania wizy; czy (potrzebujesz|wymagasz) sponsoringu wizowego
hi: क्या आपको वीजा (प्रायोजन|स्पॉन्सरशिप) की (आवश्यकता|जरूरत) है
hi-Latn: kya (aapko|apko) visa sponsorship (chahiye|ki zaroorat hai|ki jarurat hai|chahiye hogi)
= Will you now or in the future require visa sponsorship?
de: (benötigen sie|benötigst du|brauchen sie|brauchst du) (jetzt oder in zukunft|jetzt oder zukünftig|derzeit oder in zukunft|aktuell oder in zukunft) [ein] (visasponsoring|visa sponsoring|visumsponsoring|visum sponsoring|visumssponsoring)
fr: (avez vous|aurez vous) besoin (maintenant ou a l avenir|maintenant ou dans le futur|actuellement ou a l avenir) d un (parrainage|sponsoring) (de|pour un|pour le) visa
es: (necesita|necesitas|necesitara|necesitaras|requiere|requerira) [usted] (ahora o en el futuro) (patrocinio de visa|patrocinio de visado)
pt: [voce] (precisa|precisara) (agora ou no futuro) de patrocinio (de|para) visto
it: (ha|hai|avra|avrai) bisogno ora o in futuro di (sponsorizzazione|una sponsorizzazione) (del visto|per il visto)
nl: (heeft u|heb je) nu of in de toekomst [een] (visumsponsoring|visum sponsoring) nodig
pl: czy (teraz lub w przyszlosci|obecnie lub w przyszlosci) (potrzebujesz|bedziesz potrzebowac|bedziesz wymagac|potrzebuje pan pani|bedzie pan pani potrzebowac|bedzie pan pani wymagac) sponsorowania wizy; czy (potrzebujesz|bedziesz potrzebowac|bedziesz wymagac|potrzebuje pan pani|bedzie pan pani potrzebowac) (teraz lub w przyszlosci|obecnie lub w przyszlosci) sponsorowania wizy
= Are you willing to relocate?
de: @ready (umzuziehen|für diese position umzuziehen|den wohnort zu wechseln); (sind sie|bist du) umzugsbereit; umzugsbereitschaft
fr: @ready (demenager|relocaliser|relocaliser); (etes vous|seriez vous) mobile geographiquement
es: @ready (reubicarse|reubicarte|mudarse|mudarte|cambiar de residencia)
pt: @ready (se mudar|mudar de cidade|mudar se|relocar se)
it: @ready (trasferirsi|trasferirti)
nl: @ready [om] te verhuizen
pl: @ready (do relokacji|na relokacje|sie przeprowadzic|przeprowadzic sie|do przeprowadzki)
hi: क्या आप (स्थानांतरित होने|स्थानांतरण|दूसरे शहर में जाने) के लिए तैयार हैं
hi-Latn: kya (aap|tum) (relocate|shift) (kar|ho) (sakte|sakti) (hain|ho|hai); kya (aap|tum) (relocate|relocation) (karne ke liye|ke liye) (ready|taiyar|tayyar|willing) (hain|ho|hai)
= Are you willing to relocate to {city}?
de: @ready nach {city} umzuziehen
fr: @ready demenager a {city}
es: @ready (mudarse|mudarte|reubicarse|reubicarte|trasladarse|trasladarte) a {city}
pt: @ready (se mudar|mudar se) para {city}
it: @ready (trasferirsi|trasferirti) a {city}
nl: @ready [om] naar {city} te verhuizen
pl: @ready (do relokacji|przeprowadzic sie|do przeprowadzki) do {city}
hi-Latn: kya (aap|tum) {city} (relocate|shift) (kar|ho) (sakte|sakti) (hain|ho|hai); kya (aap|tum) {city} (relocate karne|shift hone) ke liye (ready|taiyar|tayyar) (hain|ho|hai)
= Are you currently based in {city}?
de: (wohnen sie|wohnst du|leben sie|lebst du) (derzeit|aktuell|zurzeit) in {city}
fr: (habitez vous|residez vous|vivez vous) actuellement a {city}
es: (vive|vives|reside|resides) [usted] actualmente en {city}
pt: voce (mora|reside|vive) atualmente em {city}
it: (vive|vivi|risiede|risiedi) attualmente a {city}
nl: (woont u|woon je) momenteel in {city}
pl: czy (obecnie|aktualnie) mieszkasz w {city}
hi-Latn: kya (aap|tum) (abhi|currently) {city} (me|mein) (rehte|rahte|rehti) (hain|ho|hai)
= Are you willing to travel?
de: @ready (zu reisen|dienstreisen zu unternehmen); (sind sie|bist du) reisebereit; reisebereitschaft
fr: @ready (voyager|deplacer|effectuer des deplacements)
es: @ready viajar
pt: @ready viajar
it: @ready viaggiare
nl: @ready [om] te reizen
pl: @ready (do podrozy sluzbowych|podrozowac|na podroze sluzbowe|do wyjazdow sluzbowych)
hi: क्या आप यात्रा (करने के लिए|के लिए) तैयार हैं
hi-Latn: kya (aap|tum) travel (karne ke liye|ke liye) (ready|taiyar|tayyar|willing) (hain|ho|hai)
= Are you willing to work in shifts?
de: @ready (im schichtdienst|in schichten|im schichtbetrieb) zu arbeiten; (sind sie|bist du) bereit zur schichtarbeit
fr: @ready travailler (en equipes|en horaires decales|en rotation|en equipes successives)
es: @ready trabajar (por turnos|en turnos|en turnos rotativos)
pt: @ready trabalhar (em turnos|por turnos)
it: @ready lavorare (su turni|a turni)
nl: @ready [om] in ploegendienst te werken
pl: @ready (do pracy zmianowej|pracowac w systemie zmianowym|pracowac na zmiany|do pracy w systemie zmianowym)
hi: क्या आप शिफ्ट में काम करने के लिए तैयार हैं
hi-Latn: kya (aap|tum) (shift|shifts|rotational shift|rotational shifts) (me|mein) kaam (kar sakte|kar sakti|karne ke liye ready|karne ke liye taiyar) (hain|ho|hai)
= Are you willing to work night shifts?
de: @ready (in nachtschicht|in der nachtschicht|nachtschicht|nachts) zu arbeiten
fr: @ready travailler (de nuit|la nuit|en equipe de nuit)
es: @ready trabajar (en turno de noche|en turnos de noche|en turnos nocturnos|en el turno de noche|en el turno nocturno)
pt: @ready trabalhar (no turno da noite|em turnos noturnos|no turno noturno); [voce] (aceita|aceitaria) trabalhar (no turno da noite|em turnos noturnos|no turno noturno)
it: @ready lavorare (su turni notturni|nei turni notturni|di notte)
nl: @ready [om] (nachtdiensten te draaien|in nachtdienst te werken|in de nachtdienst te werken)
pl: @ready (do pracy w nocy|pracowac w nocy|do pracy na nocne zmiany|pracowac na nocne zmiany|do pracy na nocnej zmianie)
hi: क्या आप (नाइट शिफ्ट|रात की पाली|रात की शिफ्ट) में काम करने के लिए तैयार हैं
hi-Latn: kya (aap|tum) night (shift|shifts) (me|mein) kaam (kar sakte|kar sakti|karne ke liye ready|karne ke liye taiyar) (hain|ho|hai)
= Are you willing to travel for work?
de: @ready (beruflich|geschäftlich) zu reisen
fr: @ready voyager pour (le travail|affaires)
es: @ready viajar por (trabajo|negocios)
pt: @ready viajar (a trabalho|por trabalho)
it: @ready viaggiare per lavoro
nl: @ready [om] voor [het|uw|je] werk te reizen
pl: @ready podrozowac sluzbowo
= Are you 18 years of age or older?
de: (sind sie|bist du) (mindestens 18 [jahre alt]|18 [jahre alt] oder älter|über 18 [jahre alt]); (ich bin|sind sie) mindestens 18 jahre alt; (haben sie|hast du) das 18 lebensjahr [bereits] vollendet; (sind sie|bist du) volljährig 18
fr: (avez vous|as tu) (18 ans ou plus|au moins 18 ans|plus de 18 ans); (etes vous|es tu) (age de 18 ans ou plus|age d au moins 18 ans)
es: (tiene|tienes) [usted] (18 anos o mas|al menos 18 anos|mas de 18 anos|18 anos de edad o mas); (es|eres) [usted] mayor de 18 anos
pt: [voce] tem (18 anos ou mais|pelo menos 18 anos|mais de 18 anos|no minimo 18 anos); [voce] e maior de 18 anos
it: (ha|hai) (18 anni o piu|almeno 18 anni|piu di 18 anni|compiuto 18 anni)
nl: (bent u|ben je) (18 jaar of ouder|minimaal 18 jaar [oud]|ten minste 18 jaar [oud]|ouder dan 18 [jaar])
pl: czy (masz|ukonczyles|ukonczylas|ma pan pani|ukonczyl pan) (ukonczone 18 lat|18 lat lub wiecej|co najmniej 18 lat|18 lat|18 rok zycia|powyzej 18 lat)
hi: क्या आपकी (आयु|उम्र) 18 (वर्ष|साल) या (अधिक|उससे अधिक|उससे ज्यादा) है; क्या आप 18 (वर्ष|साल) या उससे अधिक (के|आयु के|उम्र के) हैं
hi-Latn: kya (aapki|apki) (age|umar|umr) 18 [saal|years] (ya usse zyada|se zyada|se upar|ya usse upar|plus) hai; kya (aap|tum) 18 [saal|years] (ya usse zyada|se upar|se bade) [ke] (hain|ho|hai)
= Are you of legal age?
de: (sind sie|bist du) volljährig
fr: (etes vous|es tu) (majeur|majeure)
es: (es|eres) [usted] mayor de edad
pt: [voce] e maior de idade
it: (e|sei) maggiorenne
nl: (bent u|ben je) meerderjarig
pl: czy (jestes|jest pan pani) (pelnoletni|pelnoletnia|osoba pelnoletnia)
= Do you have a valid driver's license?
de: (haben sie|hast du|besitzen sie|verfügen sie über) einen [gültigen] führerschein; gültiger führerschein
fr: @have (le|un) permis de conduire [valide|en cours de validite]
es: @have [licencia de conducir|carnet de conducir|permiso de conducir] [valida|vigente|valido]
pt: @have (carteira de motorista|carteira nacional de habilitacao|carta de conducao|cnh) [valida]
it: @have [la] patente [di guida] [valida]; e in possesso [di] [una|della] patente [di guida] [valida|b valida]
nl: @have een [geldig] rijbewijs
pl: czy (masz|posiadasz|ma pan pani|posiada pan pani) [wazne] prawo jazdy
hi: क्या आपके पास [वैध] ड्राइविंग लाइसेंस है
hi-Latn: [kya] (aapke|apke) (paas|pas) [valid] driving (licence|license) (hai|h) [kya|kia|ya nahi]; kya (aapke|apke) (paas|pas|pass) valid driving (licence|license) (hai|h)
= How did you hear about this job?
de: (wie|wo) (haben sie|hast du|sind sie|bist du) (von|auf) (dieser|diese|der) (stelle|stellenanzeige|position|ausschreibung) (erfahren|aufmerksam geworden|gehört); (wie|wodurch) (sind sie|bist du) auf (uns|diese stelle) aufmerksam geworden; woher kennen sie uns
fr: comment avez vous (entendu parler de|connu|decouvert|eu connaissance de) (ce poste|cette offre|cette offre d emploi|cette opportunite|nous|notre entreprise)
es: como (se entero|te enteraste|supo|supiste|conocio) (de|sobre) (este puesto|esta oferta|esta vacante|esta oferta de empleo|nosotros|este trabajo)
pt: como [voce] (soube|ficou sabendo|conheceu|tomou conhecimento) (desta vaga|dessa vaga|da vaga|sobre a vaga|sobre esta vaga|deste emprego)
it: come (e|sei) venuto a conoscenza di (questa posizione|questa offerta|questo lavoro|noi); come (ha|hai) saputo di (questa posizione|questa offerta|noi)
nl: hoe (heeft u|heb je) (over deze vacature gehoord|deze vacature gevonden|van deze vacature gehoord); hoe (bent u|ben je) bij ons terechtgekomen
pl: (skad|jak) (dowiedziales sie|dowiedzialas sie|dowiedziales as sie|wiesz|dowiedzial a sie pan pani) o (tej ofercie|tej ofercie pracy|tym stanowisku|nas|tej pracy)
hi: आपको इस (नौकरी|पद) के बारे में कैसे पता चला
hi-Latn: (aapko|apko) (is|iss) job ke (baare|bare) (me|mein) (kaise|kahan se) pata chala
= Have you previously worked for {company}?
de: (haben sie|hast du) (bereits|schon einmal|schon mal|früher|zuvor|jemals) (bei|für) {company} gearbeitet
fr: avez vous deja travaille (chez|pour) {company}
es: (ha|has) trabajado (anteriormente|antes|alguna vez|previamente) (en|para) {company}
pt: [voce] ja trabalhou (na|no|para a|para o|em|para) {company}
it: (ha|hai) (gia lavorato|mai lavorato|lavorato in precedenza) (per|in|presso) {company}
nl: (heeft u|heb je) (eerder|ooit) (bij|voor) {company} gewerkt
pl: czy (pracowales|pracowalas|pracowales as|pracowal a pan pani) (wczesniej|kiedykolwiek|juz) (w|dla) {company}
hi-Latn: kya (aapne|apne) pehle {company} (me|mein) kaam kiya hai
= Are you currently employed?
de: (sind sie|bist du) (derzeit|aktuell|zurzeit|momentan) (beschäftigt|berufstätig|angestellt|in einem arbeitsverhältnis)
fr: (etes vous|es tu) actuellement (en poste|employe|employee|employe e|salarie|en emploi)
es: (esta|estas) [usted] (trabajando actualmente|actualmente empleado|empleado actualmente|trabajando)
pt: [voce] esta (empregado atualmente|atualmente empregado|trabalhando atualmente|atualmente trabalhando)
it: (e|sei) attualmente (occupato|impiegato|occupata|impiegata)
nl: (bent u|ben je) momenteel (in dienst|werkzaam|aan het werk)
pl: czy (obecnie|aktualnie) (pracujesz|jestes zatrudniony|jestes zatrudniona); czy jestes (obecnie|aktualnie) (zatrudniony|zatrudniona)
hi: क्या आप वर्तमान में (कार्यरत|नौकरी में) हैं
hi-Latn: kya (aap|tum) (abhi|currently) (job|kaam|naukri) (kar rahe|kar rahi) (hain|ho|hai)
= What is your highest level of education?
de: (was ist|welches ist|nennen sie) [@your|der] (höchster bildungsabschluss|höchste abschluss|höchster abschluss|höchstes bildungsniveau); höchster bildungsabschluss; höchster abschluss
fr: [@what] (niveau d etudes le plus eleve|plus haut niveau d etudes|plus haut diplome obtenu|diplome le plus eleve)
es: [@what] (nivel de estudios mas alto [alcanzado]|maximo nivel de estudios|nivel mas alto de estudios|nivel educativo mas alto)
pt: [@what] (nivel mais alto de escolaridade|maior nivel de escolaridade|nivel de escolaridade mais alto)
it: [@what] (titolo di studio piu alto [conseguito]|livello di istruzione piu alto|titolo di studio piu elevato)
nl: [@what] (hoogst genoten opleiding|hoogste opleidingsniveau|hoogst behaalde opleiding)
pl: [@what] (najwyzszy poziom wyksztalcenia|najwyzsze wyksztalcenie|najwyzszy uzyskany poziom wyksztalcenia)
hi: [@your] (उच्चतम शिक्षा|उच्चतम योग्यता|उच्चतम शैक्षिक योग्यता|उच्चतम शैक्षणिक योग्यता|सर्वोच्च शैक्षणिक योग्यता) [क्या है]
hi-Latn: @your (highest qualification|highest education) [kya] [hai]
= Do you speak {language}?
de: (sprechen sie|sprichst du) {language}
fr: (parlez vous|parles tu) {language}
es: (habla|hablas) [usted] {language}
pt: [voce] fala {language}
it: (parla|parli) {language}
nl: (spreekt u|spreek je) {language}
pl: czy (mowisz|znasz|mowi pan pani) (po|jezyk) {language}
hi: क्या आप {language} बोलते हैं
hi-Latn: kya (aap|tum) {language} (bolte|bol sakte|bol sakti) (hain|ho|hai)
= What is your level of {language}?
de: (wie gut|wie) (sprechen sie|sind ihre|sind deine) {language} (kenntnisse|sprachkenntnisse); wie gut (sprechen sie|sprichst du) {language}; {language} (kenntnisse|sprachkenntnisse|sprachniveau); [@what] {language} (niveau|sprachniveau)
fr: [@what] niveau (d|de|en) {language}; niveau (d|de|en) {language}
es: [@what] nivel de {language}
pt: [@what] nivel de {language}
it: [@what] (livello di|livello d) {language}
nl: [@what] niveau (van het|in het|van) {language}; hoe goed (spreekt u|spreek je) {language}; niveau {language}
pl: [@what] (poziom znajomosci|znajomosc) [jezyka] {language}; poziom jezyka {language}
hi: {language} [भाषा] का स्तर
= Why do you want to work for us?
de: warum (möchten sie|möchtest du|wollen sie) (bei|für) uns arbeiten
fr: pourquoi (souhaitez vous|voulez vous) (nous rejoindre|travailler chez nous|travailler avec nous)
es: por que (quiere|quieres|desea) trabajar (con nosotros|en nuestra empresa)
pt: por que [voce] (quer|deseja|gostaria de) trabalhar (conosco|na nossa empresa)
it: perche (vuole|vuoi|vorrebbe|vorresti) lavorare (con noi|per noi)
nl: waarom (wilt u|wil je) (bij|voor) ons werken
pl: dlaczego (chcesz|chcialbys|chcialabys) (u nas pracowac|pracowac u nas|dla nas pracowac)
hi-Latn: (aap|tum) (hamari company|hamare saath|humare saath) (me|mein) kyu[n] kaam karna chahte (hain|ho|hai)
= Are you willing to undergo a background check?
de: @ready [sich] einer (hintergrundüberprüfung|hintergrundprüfung|zuverlässigkeitsüberprüfung) zu unterziehen
fr: (accepteriez vous|acceptez vous) [de] [vous soumettre a] une verification de vos antecedents; @ready vous soumettre a une verification de vos antecedents
es: @ready someterse a una (verificacion|comprobacion) de antecedentes
pt: @ready passar por uma verificacao de antecedentes
it: @ready sottoporsi a (una verifica|un controllo) dei precedenti
nl: @ready [om] een achtergrondcontrole te ondergaan
pl: @ready poddac sie (weryfikacji przeszlosci|sprawdzeniu przeszlosci)
= Do you have a criminal record?
de: (sind sie|bist du) vorbestraft
fr: avez vous un casier judiciaire
es: @have antecedentes penales
pt: @have antecedentes criminais
it: @have precedenti penali
nl: @have een strafblad
pl: czy (byles|bylas|byl a pan pani) (karany|karana)
= Do you have a disability?
de: (haben sie|hast du) eine behinderung
fr: (avez vous un|etes vous en situation de) handicap
es: @have [alguna|una] discapacidad
pt: @have (alguma|uma) deficiencia; [voce] e pessoa com deficiencia
it: @have [una] disabilita
nl: @have een (beperking|handicap)
hi: क्या आपको कोई विकलांगता है
= Do you have a disability certificate?
pl: czy (posiadasz|masz) orzeczenie o niepelnosprawnosci
= I agree to the processing of my personal data.
de: (ich stimme|hiermit stimme ich) der verarbeitung meiner [personenbezogenen] daten zu; (ich willige|hiermit willige ich) in die verarbeitung meiner [personenbezogenen] daten ein; ich bin mit der verarbeitung meiner [personenbezogenen] daten einverstanden
fr: j accepte le traitement de mes donnees [personnelles|a caractere personnel]; je consens au traitement de mes donnees [personnelles|a caractere personnel]
es: (acepto|autorizo|doy mi consentimiento para|consiento) el tratamiento de mis datos [personales]
pt: (aceito|autorizo|concordo com|consinto com) o tratamento dos meus dados [pessoais]
it: (acconsento al|autorizzo il|do il consenso al) trattamento dei miei dati [personali]
nl: ik ga akkoord met de verwerking van mijn [persoonlijke] (gegevens|persoonsgegevens); ik geef toestemming voor de verwerking van mijn (gegevens|persoonsgegevens)
pl: (wyrazam zgode|zgadzam sie) na przetwarzanie moich danych [osobowych]
hi: मैं अपने [व्यक्तिगत] डेटा के प्रसंस्करण के लिए सहमत हूं; मैं अपने [व्यक्तिगत] डेटा के प्रसंस्करण के लिए सहमति देता हूं
= I have read and accept the privacy policy.
de: ich habe die (datenschutzerklärung|datenschutzbestimmungen|datenschutzhinweise) gelesen und (akzeptiere sie|akzeptiere diese|akzeptiert|stimme zu|stimme ihr zu)
fr: j ai lu et [j] accepte la politique de confidentialite
es: he leido y acepto la politica de privacidad
pt: li e (aceito|concordo com) a politica de privacidade
it: ho letto e accetto l informativa sulla privacy
nl: ik heb (het privacybeleid|de privacyverklaring) gelezen en ga [hiermee|ermee] akkoord
pl: (zapoznalem sie z|zapoznalam sie z|przeczytalem i akceptuje) (polityka prywatnosci|polityke prywatnosci) [i ja akceptuje]
"""

# Complete labels of a person's own name, email and phone in scripts without phrase tables, plus spellings the Hindi tables lack.
# Only the whole label counts, so a label that also names a father, a company or an emergency stays unread. Written as
# question_canonical._label_key() leaves them: no spaces in Chinese, Japanese and Korean, one alef in Arabic.
IDENTITY_LABELS = {
    "Full name": {
        "hi": "नाम|पूरा नाम|पूर्ण नाम",
        "ko": "이름|성명|성함|전체이름|이름전체|성과이름|성및이름|본인성명|지원자성명|지원자이름",
        "ar": "الاسم|الاسم الكامل|الاسم بالكامل|اسمك|اسمك الكامل|الاسم الاول واسم العايلة|الاسم الاول واسم العائلة",
        "he": "שם|השם|שם מלא|השם המלא|שמך|שמך המלא|שם פרטי ושם משפחה|שם פרטי ומשפחה",
        "zh": "姓名|全名|真实姓名|真實姓名|中文姓名|申请人姓名|申請人姓名|应聘者姓名|候选人姓名", "ja": "氏名|お名前|名前|ご氏名|ご芳名|フルネーム|応募者氏名|姓名",
        "ru": "фио|ф и о|полное имя|фамилия имя отчество|имя и фамилия|фамилия и имя|фамилия имя|ваше имя и фамилия|ваше фио", "tr": "ad soyad|adı soyadı|adınız soyadınız|ad ve soyad|adınız ve soyadınız|tam ad|tam adınız|isim soyisim",
        "en": "name|full name|your name|complete name"},
    "First name": {
        "hi": "पहला नाम|प्रथम नाम|फर्स्ट नेम", "ko": "이름만", "ar": "الاسم الاول|اسمك الاول", "he": "שם פרטי|השם הפרטי|שמך הפרטי", "zh": "名", "ja": "名(漢字)", "ru": "имя|ваше имя", "tr": "adınız|isminiz|ilk ad",
        "es": "nombre de pila", "en": "first name|given name"},
    "Last name": {
        "hi": "उपनाम|अंतिम नाम|कुलनाम|कुल नाम|सरनेम|लास्ट नेम", "ko": "성|성씨", "ar": "اسم العائلة|الاسم الاخير|اسم عائلتك", "he": "שם משפחה|שם המשפחה|שם משפחתך", "zh": "姓|姓氏", "ja": "姓(漢字)|苗字|名字(姓)", "ru": "фамилия|ваша фамилия", "tr": "soyad|soyadı|soyadınız|soyisim", "en": "last name|surname|family name"},
    "Email address": {
        "hi": "ईमेल|ईमेल पता|ई मेल|ई मेल पता|ईमेल आईडी|ई मेल आईडी|ईमेल आइडी|ईमेल एड्रेस|मेल आईडी",
        "ko": "이메일|이메일주소|전자우편|전자우편주소|전자메일|전자메일주소|메일주소|email주소|이메일확인",
        "ar": "البريد الالكتروني|عنوان البريد الالكتروني|بريد الكتروني|بريدك الالكتروني|عنوان بريدك الالكتروني|الايميل|ايميل|ايميلك",
        "he": "אימייל|האימייל|דואל|דואר אלקטרוני|כתובת אימייל|כתובת האימייל|כתובת דואל|כתובת דואר אלקטרוני|מייל|כתובת מייל|אימייל שלך|כתובת האימייל שלך|כתובת המייל שלך",
        "zh": "邮箱|邮箱地址|电子邮箱|电子邮箱地址|电子邮件|电子邮件地址|邮件地址|电邮|电邮地址|email地址|電子郵件|電子郵件地址|電子郵箱|電子信箱|電郵|電郵地址|郵箱|email信箱|个人邮箱|個人郵箱",
        "ja": "メールアドレス|メール|eメール|eメールアドレス|emailアドレス|電子メール|電子メールアドレス|メルアド|メールアドレス確認用|メールアドレス確認",
        "ru": "электронная почта|адрес электронной почты|ваша электронная почта|эл почта|e mail адрес|email адрес|имейл|почта", "tr": "e posta|eposta|e posta adresi|eposta adresi|e posta adresiniz|eposta adresiniz|e postanız",
        "en": "email|e mail|email address|e mail address|email id"},
    "Phone number": {
        "hi": "फोन|फोन नंबर|मोबाइल|मोबाइल नंबर|दूरभाष|संपर्क नंबर|मोबाइल नं|फोन नं|मोबाइल संख्या|फोन संख्या|दूरभाष संख्या|दूरभाष नंबर|मोबाइल फोन नंबर|मोबाइल फोन|टेलीफोन नंबर",
        "ko": "전화|전화번호|휴대폰|휴대폰번호|휴대전화|휴대전화번호|핸드폰|핸드폰번호|모바일번호|모바일|연락처|연락처번호|연락가능한전화번호",
        "ar": "رقم الهاتف|الهاتف|رقم هاتفك|رقم الجوال|الجوال|رقم جوالك|رقم الموبايل|الموبايل|رقم المحمول|رقم الهاتف المحمول|الهاتف المحمول|رقم الهاتف الجوال|الهاتف الجوال|رقم الهاتف النقال",
        "he": "טלפון|הטלפון|מספר טלפון|מספר הטלפון|טלפון נייד|מספר טלפון נייד|נייד|מספר נייד|מספר הנייד|פלאפון|מספר פלאפון|טלפון סלולרי|מספר הטלפון שלך|הטלפון שלך|מספר הטלפון הנייד שלך",
        "zh": "电话|电话号码|手机|手机号|手机号码|联系电话|移动电话|移动电话号码|電話|電話號碼|手機|手機號|手機號碼|手機號碼|聯絡電話|聯絡電話號碼|行動電話|行動電話號碼|流動電話|個人電話|个人手机",
        "ja": "電話番号|携帯電話|携帯電話番号|携帯番号|携帯|連絡先電話番号|日中連絡のつく電話番号|tel",
        "ru": "телефон|номер телефона|ваш телефон|ваш номер телефона|мобильный телефон|номер мобильного телефона|мобильный|контактный телефон", "tr": "telefon numarası|telefon numaranız|cep telefonu|cep telefonu numarası|cep telefonunuz|telefonunuz|cep numarası",
        "en": "phone|phone number|mobile|mobile number|telephone|telephone number|cell phone|contact number"},
    # ---- who somebody else in the block is: the boxes beside such a label are not the applicant's
    "Relationship": {
        "hi": "रिश्ता|संबंध|सम्बन्ध|आपसे संबंध|आपसे रिश्ता|आवेदक से संबंध", "ko": "관계|본인과의관계|지원자와의관계|지원자와관계|본인과관계", "ar": "صلة القرابة|القرابة|العلاقة|درجة القرابة|صلة القرابة بك", "he": "קרבה|קשר|קירבה|קרבת משפחה|סוג הקשר|הקשר אליך",
        "zh": "关系|與您的關係|与您的关系|与本人关系|與本人關係|与申请人关系|關係|亲属关系", "ja": "続柄|関係|ご関係|本人との関係|応募者との関係|本人との続柄|あなたとの関係",
        "ru": "степень родства|кем приходится|отношение к вам|родство", "tr": "yakınlık|yakınlık derecesi|yakınlığı|akrabalık derecesi|ilişki",
        "de": "verwandtschaftsgrad|verwandtschaftsverhältnis|beziehung|beziehung zu ihnen|verhältnis zu ihnen|beziehung zum bewerber", "fr": "lien de parenté|lien|lien avec vous|relation|lien avec le candidat|lien de parenté avec vous",
        "es": "parentesco|relación|relación con usted|relación con el candidato|vínculo", "pt": "parentesco|grau de parentesco|relação|relação com você|relação com o candidato|vínculo", "it": "parentela|grado di parentela|relazione|rapporto con lei|relazione con il candidato",
        "nl": "relatie|verwantschap|relatie tot u|relatie met u|relatie tot sollicitant", "pl": "pokrewieństwo|stopień pokrewieństwa|relacja|relacja z kandydatem"},
    # ---- numbers and cards of a state: named, so that only the owner answers them
    "Passport number": {
        "hi": "पासपोर्ट नंबर|पासपोर्ट संख्या", "ko": "여권번호", "ar": "رقم جواز السفر|رقم الجواز", "he": "מספר דרכון|מספר הדרכון", "zh": "护照号码|护照号|護照號碼", "ja": "パスポート番号|旅券番号", "ru": "номер паспорта|серия и номер паспорта|паспортные данные", "tr": "pasaport numarası|pasaport no",
        "de": "reisepassnummer|passnummer|nummer des reisepasses", "fr": "numéro de passeport|n de passeport", "es": "número de pasaporte|pasaporte número", "pt": "número do passaporte|número de passaporte", "it": "numero di passaporto|numero passaporto|numero del passaporto", "nl": "paspoortnummer", "pl": "numer paszportu|nr paszportu"},
    "National ID number": {
        "hi": "पहचान पत्र संख्या|पहचान पत्र नंबर", "ko": "주민등록번호|주민번호|외국인등록번호", "ar": "رقم الهوية|رقم الهوية الوطنية|رقم بطاقة الهوية|رقم الاقامة|الرقم القومي|رقم الهوية الاماراتية", "he": "תעודת זהות|מספר תעודת זהות|מספר זהות|תז|מספר תז", "zh": "身份证号码|身份证号|身份证|身份證號碼|身份證字號|居民身份证号码|证件号码",
        "ja": "マイナンバー|個人番号|マイナンバーカード番号|在留カード番号", "ru": "номер удостоверения личности|номер id карты", "tr": "tc kimlik no|tc kimlik numarası|t c kimlik no|t c kimlik numarası|kimlik numarası|kimlik no", "de": "personalausweisnummer|ausweisnummer|nummer des personalausweises",
        "fr": "numéro de carte d'identité|numéro de carte nationale d'identité|numéro cni", "es": "dni|dni nie|dni o nie|número de dni|número de dni o nie|número de nie|número de dni nie|curp|cédula de identidad|número de cédula", "pt": "rg|número do rg|número de rg|cartão de cidadão|número do cartão de cidadão", "it": "numero carta d'identità|numero di carta d'identità|numero della carta d'identità",
        "nl": "bsn|bsn nummer|burgerservicenummer", "pl": "pesel|numer pesel|nr pesel|numer dowodu osobistego|nr dowodu osobistego"},
    "Tax ID number": {
        "ru": "инн", "tr": "vergi numarası|vergi kimlik numarası|vergi no", "de": "steuer id|steuer identifikationsnummer|steueridentifikationsnummer|steuernummer|steuerliche identifikationsnummer|idnr", "fr": "numéro fiscal|numéro d'identification fiscale", "es": "nif|número de identificación fiscal|rfc", "pt": "cpf|número do cpf|número de cpf|nif|número de contribuinte", "it": "codice fiscale", "pl": "nip|numer nip"},
    "Social security number": {
        "ko": "사회보장번호", "ar": "رقم الضمان الاجتماعي|رقم التامين الاجتماعي", "zh": "社保号|社会保障号码", "ja": "基礎年金番号|年金番号|雇用保険番号|雇用保険被保険者番号", "ru": "снилс|номер снилс", "tr": "sgk numarası|sosyal güvenlik numarası", "de": "sozialversicherungsnummer|sv nummer|rentenversicherungsnummer",
        "fr": "numéro de sécurité sociale|n de sécurité sociale", "es": "número de la seguridad social|número de seguridad social|número de afiliación a la seguridad social", "pt": "número da segurança social|pis|pis pasep|número do pis|nis", "it": "numero di previdenza sociale"},
    "Driving licence number": {
        "hi": "ड्राइविंग लाइसेंस नंबर|ड्राइविंग लाइसेंस संख्या", "ko": "운전면허번호|운전면허증번호", "ar": "رقم رخصة القيادة", "he": "מספר רישיון נהיגה", "zh": "驾驶证号|驾照号码|驾驶证号码", "ja": "運転免許証番号|免許証番号", "ru": "номер водительского удостоверения", "tr": "ehliyet numarası|sürücü belgesi numarası",
        "de": "führerscheinnummer", "fr": "numéro de permis de conduire", "es": "número de licencia de conducir|número de carné de conducir|número de permiso de conducir", "pt": "número da carteira de motorista|número da cnh|cnh", "it": "numero di patente|numero patente", "nl": "rijbewijsnummer", "pl": "numer prawa jazdy"},
    "PAN number": {"hi": "पैन नंबर|पैन|पैन कार्ड|पैन कार्ड नंबर|पैन संख्या"},
    "Aadhaar number": {"hi": "आधार नंबर|आधार|आधार संख्या|आधार कार्ड|आधार कार्ड नंबर|आधार कार्ड संख्या"},
}
# Headings of a block that is about somebody else or an earlier time, as parts of words (regular expressions, lower case). A page
# keeps such a heading even when it stands over all of its boxes. Short words stand between ( ) and count only as whole words.
HEADINGS_OF_OTHERS = {
    "de": "notfall|vorgesetzt|angehörig|ehegatt|ehefrau|ehemann|früher|vorherig|(vater|mutter|eltern|kind|bürge)", "fr": "urgence|référen|conjoint|époux|épouse|précédent|antérieur|(père|mère|enfant|enfants|tuteur)",
    "es": "emergencia|cónyuge|familiar|anterior|(padre|madre|padres|hijo|hija|tutor)", "pt": "emergência|cônjuge|anterior|(pai|mãe|filho|filha)", "it": "emergenza|coniug|genitor|precedent|(padre|madre|figlio|figlia)",
    "nl": "echtgeno|vorige|noodcontact|noodgeval|(vader|moeder|ouders|kind)", "pl": "nagły|nagłym|awaryj|małżon|rodzic|poprzedni|(ojciec|ojca|matka|matki|dziecko)",
    "ru": "экстрен|чрезвычайн|контактное лицо|контактного лица|рекоменд|поручител|супруг|родител|родствен|предыдущ|прежн|руководител|(отец|отца|мать|матери|семья|семьи|ребенок|ребенка|ребёнок|ребёнка)", "tr": "acil|referans|ebeveyn|yakınınız|önceki|(anne|baba|eş|eşiniz|veli|çocuk)",
    "hi": "आपात|संदर्भ|रेफरेंस|पिता|माता|पति|पत्नी|अभिभावक|परिवार|पिछल", "ko": "비상|긴급|추천인|보호자|부모|아버지|어머니|배우자|가족|이전|전 직장|상사|평판",
    "ar": "طوارئ|الطوارئ|مرجع|المراجع|المعرف|والد|الزوج|ولي الأمر|العائلة|أقارب|السابق|(الأب|الأم)", "he": "חירום|ממליץ|ממליצים|הורים|בן זוג|בת זוג|קודם|קודמת|(אב|אם)",
    "zh": "紧急|緊急|推荐人|推薦人|证明人|證明人|父|母|家长|家長|配偶|家属|家屬|家庭|监护|監護|担保|上一", "ja": "推薦者|保護者|家族|身元保証|前職|以前",
}
# Headings that only say "your own details", in the same languages.
OWN_HEADINGS = {
    "ko": "기본 ?정보|개인 ?정보|인적 ?사항|지원자 ?정보|연락처 ?정보", "zh": "基本信息|个人信息|个人资料|联系方式|联系信息|申请人信息|個人資料|基本資料|聯絡資料|聯絡方式", "ja": "基本情報|個人情報|応募者情報|ご?連絡先|連絡先情報",
    "ar": "المعلومات الشخصية|البيانات الشخصية|معلومات شخصية|معلومات الاتصال|بيانات الاتصال|معلومات التواصل", "he": "פרטים אישיים|פרטי קשר|פרטי התקשרות|מידע אישי",
    "ru": "личные данные|персональные данные|контактные данные|контактная информация|личная информация|основная информация|контакты", "tr": "kişisel bilgiler|kişisel bilgileriniz|iletişim bilgileri|iletişim bilgileriniz|temel bilgiler",
}
# "(예: ...)", "(例: ...)" and the names that stand in such an example.
EXAMPLE_WORDS = "예시|예|例如|例えば|例|مثال|مثلا|לדוגמה|דוגמה|उदाहरण|जैसे|например|пример|örneğin|örnek|örn|z b|zb|beispiel|ex|exemple|ejemplo|p ej|exemplo|esempio|es|bijv|np|e\\.?g|example"
SPECIMEN_NAMES = "홍길동|길동|홍|山田 ?太郎|山田|太郎|张三|張三|李四|王小明|राम कुमार|राहुल शर्मा|محمد احمد|محمد أحمد|ישראל ישראלי|иван иванов|иванов иван(?: иванович)?|ahmet yılmaz|max mustermann|erika mustermann|jean dupont|juan pérez|john doe|jane doe|john smith"
# How such a label is asked for politely: what stands before and after it, in the same writing.
IDENTITY_AROUND = {
    "hi": (r"कृपया (?:अपना |अपनी )?|अपना |अपनी |आपका |आपकी ", r" क्या है| दर्ज करें| लिखें| भरें| बताएं"),
    "ko": (r"귀하의|본인의|지원자의|당신의", r"[을를]?(?:입력|기입|작성|기재)(?:하세요|하십시오|해주세요|해주십시오|바랍니다)|(?:하이픈)?(?:없이)?(?:숫자만)?입력"),
    "ar": (r"(?:يرجى |الرجاء )?(?:ادخال |ادخل |كتابة |اكتب )|ما هو |ما ", r" الخاص بك| الخاصة بك"),
    "he": (r"(?:נא |אנא )?(?:להזין |הזן |הזינו |הכנס |הכניסו |למלא |מלאו )(?:את )?|מה ה?", r""),
    "zh": (r"(?:请|請)?(?:输入|輸入|填写|填寫|提供)?(?:您的|你的)?", r""),
    "ja": (r"[ごお]", r"を?(?:ご?入力|ご?記入)(?:してください|ください|下さい)?"),
    "ru": (r"(?:пожалуйста )?(?:введите |укажите |напишите )(?:ваше |ваш |вашу |ваши |свое |свой |свою )?", r""),
    "tr": (r"lutfen ", r" giriniz| girin| yaziniz| yazin"),
}
# "Name" and nothing more. Beside a box for the family name it is the first name.
BARE_NAMES = frozenset("name|नाम|आपका नाम|이름|الاسم|اسمك|שם|השם|שמך|名前|お名前".split("|"))

OPTIONS = {
    "de": {"ja": "Yes", "nein": "No", "nie": "Never", "sofort": "Immediately", "ab sofort": "Immediately", "männlich": "Male", "weiblich": "Female",
           "mann": "Male", "frau": "Female|Ms", "herr": "Mr", "divers": "Non-binary", "keine angabe": "Prefer not to say", "keine angaben": "Prefer not to say",
           "möchte ich nicht angeben": "Prefer not to say", "sonstige": "Other", "sonstiges": "Other", "andere": "Other", "keine": "None", "muttersprache": "Native",
           "muttersprachlich": "Native", "fließend": "Fluent", "verhandlungssicher": "Business fluent", "grundkenntnisse": "Basic", "gut": "Good", "sehr gut": "Very good", "fortgeschritten": "Advanced",
           "anfänger": "Beginner", "vollzeit": "Full-time", "teilzeit": "Part-time", "bitte wählen": "Select an option", "bitte auswählen": "Select an option", "arbeitsuchend": "Unemployed",
           "abitur": "High school diploma", "ausbildung": "Vocational training", "berufsausbildung": "Vocational training", "promotion": "Doctorate", "gute kenntnisse": "Good"},
    "fr": {"oui": "Yes", "non": "No", "jamais": "Never", "immediatement": "Immediately", "immediat": "Immediately", "homme": "Male", "femme": "Female", "masculin": "Male", "feminin": "Female",
           "monsieur": "Mr", "m": "Mr", "madame": "Ms", "mme": "Ms", "mademoiselle": "Miss", "autre": "Other", "autres": "Other", "aucun": "None", "aucune": "None", "non binaire": "Non-binary",
           "je prefere ne pas repondre": "Prefer not to say", "je ne souhaite pas repondre": "Prefer not to say", "ne souhaite pas repondre": "Prefer not to say", "langue maternelle": "Native",
           "courant": "Fluent", "bilingue": "Bilingual", "intermediaire": "Intermediate", "debutant": "Beginner", "avance": "Advanced", "notions": "Basic", "temps plein": "Full-time",
           "temps partiel": "Part-time", "selectionnez": "Select an option", "veuillez selectionner": "Select an option", "baccalaureat": "High school diploma", "licence": "Bachelor's degree", "licence bachelor": "Bachelor's degree", "bac 3": "Bachelor's degree", "bac 5": "Master's degree", "doctorat": "Doctorate"},
    "es": {"si": "Yes", "no": "No", "nunca": "Never", "inmediatamente": "Immediately", "inmediata": "Immediately", "de inmediato": "Immediately", "hombre": "Male", "mujer": "Female", "masculino": "Male",
           "femenino": "Female", "senor": "Mr", "sr": "Mr", "senora": "Ms", "sra": "Ms", "srta": "Miss", "otro": "Other", "otros": "Other", "otra": "Other", "ninguno": "None", "ninguna": "None", "no binario": "Non-binary",
           "prefiero no decirlo": "Prefer not to say", "prefiero no responder": "Prefer not to say", "prefiero no contestar": "Prefer not to say", "nativo": "Native", "lengua materna": "Native", "fluido": "Fluent",
           "intermedio": "Intermediate", "principiante": "Beginner", "avanzado": "Advanced", "basico": "Basic", "tiempo completo": "Full-time", "jornada completa": "Full-time", "medio tiempo": "Part-time",
           "media jornada": "Part-time", "seleccione": "Select an option", "seleccione una opcion": "Select an option", "bachillerato": "High school diploma", "educacion secundaria": "High school diploma", "grado": "Bachelor's degree", "grado universitario": "Bachelor's degree", "licenciatura": "Bachelor's degree", "maestria": "Master's degree", "doctorado": "Doctorate"},
    "pt": {"sim": "Yes", "nao": "No", "nunca": "Never", "imediatamente": "Immediately", "imediata": "Immediately", "imediato": "Immediately", "homem": "Male", "mulher": "Female", "masculino": "Male",
           "feminino": "Female", "senhor": "Mr", "sr": "Mr", "senhora": "Ms", "sra": "Ms", "outro": "Other", "outros": "Other", "outra": "Other", "nenhum": "None", "nenhuma": "None", "nao binario": "Non-binary",
           "prefiro nao dizer": "Prefer not to say", "prefiro nao responder": "Prefer not to say", "prefiro nao informar": "Prefer not to say", "nativo": "Native", "fluente": "Fluent", "intermediario": "Intermediate",
           "intermedio": "Intermediate", "iniciante": "Beginner", "avancado": "Advanced", "basico": "Basic", "tempo integral": "Full-time", "meio periodo": "Part-time", "selecione": "Select an option",
           "selecione uma opcao": "Select an option", "ensino medio": "High school diploma", "ensino medio completo": "High school diploma", "bacharelado": "Bachelor's degree", "licenciatura": "Bachelor's degree", "graduacao": "Bachelor's degree", "mestrado": "Master's degree", "doutorado": "Doctorate", "doutoramento": "Doctorate"},
    "it": {"si": "Yes", "no": "No", "mai": "Never", "immediatamente": "Immediately", "immediata": "Immediately", "subito": "Immediately", "uomo": "Male", "donna": "Female", "maschio": "Male", "femmina": "Female",
           "maschile": "Male", "femminile": "Female", "signor": "Mr", "sig": "Mr", "signora": "Ms", "sig ra": "Ms", "altro": "Other", "nessuno": "None", "nessuna": "None", "non binario": "Non-binary",
           "preferisco non rispondere": "Prefer not to say", "preferisco non dirlo": "Prefer not to say", "madrelingua": "Native", "fluente": "Fluent", "intermedio": "Intermediate", "principiante": "Beginner",
           "avanzato": "Advanced", "base": "Basic", "tempo pieno": "Full-time", "tempo parziale": "Part-time", "seleziona": "Select an option", "seleziona un opzione": "Select an option", "diploma di maturita": "High school diploma", "laurea triennale": "Bachelor's degree", "laurea magistrale": "Master's degree", "dottorato": "Doctorate", "dottorato di ricerca": "Doctorate"},
    "nl": {"ja": "Yes", "nee": "No", "nooit": "Never", "direct": "Immediately", "per direct": "Immediately", "onmiddellijk": "Immediately", "man": "Male", "vrouw": "Female", "de heer": "Mr", "dhr": "Mr", "mevrouw": "Ms",
           "mevr": "Ms", "anders": "Other", "overig": "Other", "geen": "None", "non binair": "Non-binary", "zeg ik liever niet": "Prefer not to say", "wil ik niet zeggen": "Prefer not to say", "moedertaal": "Native",
           "vloeiend": "Fluent", "gemiddeld": "Intermediate", "beginner": "Beginner", "gevorderd": "Advanced", "basis": "Basic", "voltijd": "Full-time", "fulltime": "Full-time", "deeltijd": "Part-time",
           "parttime": "Part-time", "maak een keuze": "Select an option", "selecteer": "Select an option"},
    "pl": {"tak": "Yes", "nie": "No", "nigdy": "Never", "natychmiast": "Immediately", "od zaraz": "Immediately", "mezczyzna": "Male", "kobieta": "Female", "pan": "Mr", "pani": "Ms", "inne": "Other", "inny": "Other",
           "inna": "Other", "zadne": "None", "brak": "None", "osoba niebinarna": "Non-binary", "wole nie odpowiadac": "Prefer not to say", "nie chce podawac": "Prefer not to say", "wole nie podawac": "Prefer not to say",
           "ojczysty": "Native", "jezyk ojczysty": "Native", "biegly": "Fluent", "biegle": "Fluent", "sredniozaawansowany": "Intermediate", "poczatkujacy": "Beginner", "zaawansowany": "Advanced", "podstawowy": "Basic",
           "pelny etat": "Full-time", "wybierz": "Select an option", "wybierz opcje": "Select an option", "srednie": "High school diploma", "wyksztalcenie srednie": "High school diploma", "licencjat": "Bachelor's degree", "inzynier": "Bachelor's degree", "magister": "Master's degree", "doktorat": "Doctorate"},
    "hi": {"हां": "Yes", "हा": "Yes", "जी हां": "Yes", "नहीं": "No", "जी नहीं": "No", "कभी नहीं": "Never", "तुरंत": "Immediately", "तत्काल": "Immediately", "पुरुष": "Male", "महिला": "Female", "स्त्री": "Female",
           "श्री": "Mr", "श्रीमती": "Mrs", "सुश्री": "Ms", "अन्य": "Other", "कोई नहीं": "None", "बताना नहीं चाहते": "Prefer not to say", "मातृभाषा": "Native", "धाराप्रवाह": "Fluent", "मध्यम": "Intermediate", "प्रारंभिक": "Beginner", "12वीं": "High school diploma", "स्नातक": "Bachelor's degree", "स्नातकोत्तर": "Master's degree", "पीएचडी": "Doctorate", "चुनें": "Select an option"},
    "hi-Latn": {"haan": "Yes", "han": "Yes", "ha": "Yes", "haa": "Yes", "ji haan": "Yes", "nahi": "No", "nahin": "No", "nahi ji": "No", "turant": "Immediately", "purush": "Male", "mahila": "Female", "anya": "Other"},
}
# Degree names that every European form uses as they are.
SHARED_OPTIONS = {"bachelor": "Bachelor's degree", "bachelors": "Bachelor's degree", "master": "Master's degree", "masters": "Master's degree",
                  "mba": "MBA", "phd": "Doctorate", "ph d": "Doctorate"}
# Yes and No in further languages. Only used when both words of one language are offered together.
YES_NO = {"sv": ("ja", "nej"), "da": ("ja", "nej"), "no": ("ja", "nei"), "fi": ("kyllä", "ei"), "cs": ("ano", "ne"), "sk": ("áno", "nie"), "hu": ("igen", "nem"), "ro": ("da", "nu"),
          "tr": ("evet", "hayır"), "ru": ("да", "нет"), "uk": ("так", "ні"), "bg": ("да", "не"), "el": ("ναι", "όχι"), "ja": ("はい", "いいえ"), "zh": ("是", "否"), "ko": ("예", "아니요"),
          "ar": ("نعم", "لا"), "he": ("כן", "לא"), "id": ("ya", "tidak"), "vi": ("có", "không"), "hr": ("da", "ne"), "et": ("jah", "ei"), "lt": ("taip", "ne"), "lv": ("jā", "nē")}

UNITS = {  # singular/plural, folded -> English singular
    "de": {"jahr": "year", "jahre": "year", "jahren": "year", "monat": "month", "monate": "month", "monaten": "month", "woche": "week", "wochen": "week", "tag": "day", "tage": "day", "tagen": "day", "stunde": "hour", "stunden": "hour"},
    "fr": {"an": "year", "ans": "year", "annee": "year", "annees": "year", "mois": "month", "semaine": "week", "semaines": "week", "jour": "day", "jours": "day", "heure": "hour", "heures": "hour"},
    "es": {"ano": "year", "anos": "year", "mes": "month", "meses": "month", "semana": "week", "semanas": "week", "dia": "day", "dias": "day", "hora": "hour", "horas": "hour"},
    "pt": {"ano": "year", "anos": "year", "mes": "month", "meses": "month", "semana": "week", "semanas": "week", "dia": "day", "dias": "day", "hora": "hour", "horas": "hour"},
    "it": {"anno": "year", "anni": "year", "mese": "month", "mesi": "month", "settimana": "week", "settimane": "week", "giorno": "day", "giorni": "day", "ora": "hour", "ore": "hour"},
    "nl": {"jaar": "year", "jaren": "year", "maand": "month", "maanden": "month", "week": "week", "weken": "week", "dag": "day", "dagen": "day", "uur": "hour", "uren": "hour"},
    "pl": {"rok": "year", "roku": "year", "lat": "year", "lata": "year", "miesiac": "month", "miesiace": "month", "miesiecy": "month", "tydzien": "week", "tygodnie": "week", "tygodni": "week", "dzien": "day", "dni": "day", "godzin": "hour", "godziny": "hour",
           "latach": "year", "miesiaca": "month", "miesiacach": "month", "tygodniach": "week", "dnia": "day", "dniach": "day", "godzina": "hour", "godzinach": "hour"},
    "hi": {"साल": "year", "वर्ष": "year", "वर्षों": "year", "महीना": "month", "महीने": "month", "सप्ताह": "week", "दिन": "day", "घंटे": "hour", "सालों": "year", "महीनों": "month", "हफ्ते": "week", "हफ्तों": "week", "दिनों": "day", "घंटा": "hour", "घंटों": "hour"},
    "hi-Latn": {"saal": "year", "sal": "year", "years": "year", "year": "year", "mahina": "month", "mahine": "month", "hafta": "week", "hafte": "week", "din": "day", "ghante": "hour", "yrs": "year", "yr": "year", "month": "month", "months": "month", "mahino": "month", "week": "week", "weeks": "week",
                "day": "day", "days": "day", "dino": "day", "dinon": "day", "hours": "hour", "hrs": "hour"},
}
MORE = {  # "more than" / "at least" / "less than" / "up to" before or after an amount
    "de": ({"mehr als": "more than", "über": "more than", "mindestens": "at least", "weniger als": "less than", "unter": "less than", "bis zu": "up to", "innerhalb von": "within"}, {"oder mehr": "or more", "und mehr": "or more"}),
    "fr": ({"plus de": "more than", "au moins": "at least", "moins de": "less than", "jusqu a": "up to", "sous": "within"}, {"ou plus": "or more", "et plus": "or more"}),
    "es": ({"mas de": "more than", "al menos": "at least", "menos de": "less than", "hasta": "up to"}, {"o mas": "or more", "y mas": "or more"}),
    "pt": ({"mais de": "more than", "pelo menos": "at least", "menos de": "less than", "ate": "up to"}, {"ou mais": "or more"}),
    "it": ({"piu di": "more than", "oltre": "more than", "almeno": "at least", "meno di": "less than", "fino a": "up to"}, {"o piu": "or more"}),
    "nl": ({"meer dan": "more than", "minimaal": "at least", "minder dan": "less than", "tot": "up to", "binnen": "within"}, {"of meer": "or more"}),
    "pl": ({"ponad": "more than", "powyzej": "more than", "wiecej niz": "more than", "co najmniej": "at least", "mniej niz": "less than", "ponizej": "less than", "do": "up to"}, {"lub wiecej": "or more", "i wiecej": "or more"}),
    "hi": ({}, {"से अधिक": "more than", "से कम": "less than", "या अधिक": "or more"}),
    "hi-Latn": ({}, {"se zyada": "more than", "se kam": "less than", "ya zyada": "or more"}),
}

FUNCTION_WORDS = {  # only for recognising the language
    "de": "der die das und oder ist sind sie ihr ihre haben hast mit für von zu im den dem ein eine einen wie was wann warum welche ich du wir uns bei nicht kein keine auf als auch über werden können bitte wenn arbeiten zum zur",
    "fr": "le la les et ou est sont vous votre vos avez avec pour de des du un une quel quelle comment pourquoi je nous ne pas sur dans en au aux que qui etes ce cette notre travailler combien",
    "es": "el la los las y o es son usted su sus tiene con para de del un una cual como por que no en al esta este nuestra nuestro cuantos cuantas cuanta ha han personas cuando trabajar tu se",
    "pt": "o a os as e ou voce seu sua tem com para de do da dos das um uma qual como por que nao em no na esta este nossa nosso quantos quando trabalhar ao se",
    "it": "il lo la i gli le e o sono lei suo sua ha hai con per di del della dei un una quale come perche non in al questa questo nostra quanti quando lavorare nel che si",
    "nl": "de het een en of is zijn u uw je jouw heeft heb hebt met voor van te in op wat hoe wanneer waarom welke ik wij ons niet geen als ook over bij bent ben naar deze werken om",
    "pl": "i oraz lub czy jest sa pan pani twoj twoje masz posiadasz z ze w we na do od dla jak jaki jaka jakie kiedy dlaczego nie sie przez o co ile moich ktore jestes pracy prace",
    "hi-Latn": "aap aapka aapki aapke apka apki apke aapko apko kya hai hain ho mein me ka ki ke ko kitna kitne kitni kab kahan kaise kyu kyun nahi hain sakte sakti kar karna liye paas saal aur ya se abhi bataye bataiye tum",
    "sv": "och är att du din ditt har med för av en ett hur vad när varför inte jag vi oss på som den det kan vill arbeta",
    "da": "og er at du din dit har med for af en et hvor hvad hvornår hvorfor ikke jeg vi os på som den det kan arbejde",
    "tr": "ve bir bu ile için mi mı musunuz mısınız ne nasıl neden kaç yıl değil var",
    "ro": "și este sunt dumneavoastră aveți cu pentru de un o care cum când nu în la ani",
    "cs": "a je jsou vy váš máte s pro z jak kdy proč ne v na se jste let",
    "id": "dan apakah anda memiliki dengan untuk dari yang berapa tahun tidak di ke ini saya",
    "vi": "bạn có không là của với cho và bao nhiêu năm",
}

NEGATION = {  # folded words that negate; words that only look like it are simply not listed
    "de": "nicht kein keine keinen keinem keiner nie niemals ohne weder unfahig ausgenommen ausser ungern",
    "fr": "ne n pas non jamais sans aucun aucune ni sauf excepte hormis incapable",
    "es": "no nunca jamas sin ningun ninguna ninguno ni excepto salvo tampoco incapaz",
    "pt": "nao nunca jamais sem nenhum nenhuma nem exceto salvo incapaz",
    "it": "non senza nessun nessuna nessuno eccetto tranne incapace",
    "nl": "niet geen nooit zonder noch behalve uitgezonderd nee",
    "pl": "nie nigdy bez zaden zadna zadnego ani oprocz niezdolny",
    "hi": "नहीं न ना मत बिना नही",
    "hi-Latn": "nahi nahin nahi na mat bina nhi",
}

# Meaning that must be present on both sides of a translation, or on neither. English side first.
FACTS = {
    "current": (r"\b(?:current(?:ly)?|present(?:ly)?|now|at the moment|today|existing)\b", {
        "de": "aktuell\\w*|derzeit\\w*|zurzeit|momentan\\w*|gegenwartig\\w*|jetzt|jetzig\\w*|heutig\\w*", "fr": "actuel\\w*|maintenant|en ce moment|a ce jour", "es": "actual\\w*|ahora|hoy|vigente",
        "pt": "atual\\w*|actual\\w*|agora|hoje", "it": "attual\\w*|ora|adesso", "nl": "huidig\\w*|momenteel|nu|op dit moment", "pl": "obecn\\w*|aktualn\\w*|teraz", "hi": "वर्तमान|अभी", "hi-Latn": "current|abhi|filhaal"}),
    "expected": (r"\b(?:expect\w*|desired?|wish\w*|would like|requested|preferred|target)\b", {
        "de": "\\w*wunsch\\w*|erwart\\w*|\\w*vorstellung\\w*|bevorzugt\\w*|mochten|angestrebt\\w*", "fr": "souhait\\w*|attend\\w*|attente\\w*|pretention\\w*|prefer\\w*|desir\\w*|voudri\\w*", "es": "dese\\w*|esper\\w*|expectativ\\w*|pretens\\w*|prefer\\w*|aspiracion\\w*|gustaria",
        "pt": "desej\\w*|esper\\w*|expectativ\\w*|pretend\\w*|pretens\\w*|prefer\\w*|gostaria", "it": "desider\\w*|aspett\\w*|prefer\\w*|pretes\\w*|vorre\\w*", "nl": "gewenst\\w*|verwacht\\w*|voorkeur\\w*|\\w*wens|zou willen|graag", "pl": "oczekiw\\w*|preferowan\\w*|pozadan\\w*|chcial\\w*", "hi": "अपेक्षित|पसंद\\w*", "hi-Latn": "expect\\w*|pasand"}),
    "past": (r"\b(?:previous(?:ly)?|former(?:ly)?|past|ever|before|already|last|prior|earlier)\b", {
        "de": "bereits|fruher\\w*|zuvor|vorherig\\w*|ehemalig\\w*|jemals|schon|letzt\\w*|zuletzt|bisherig\\w*", "fr": "deja|precedent\\w*|anterieur\\w*|ancien\\w*|dernier\\w*|auparavant|avant", "es": "anterior\\w*|antes|previ\\w*|alguna vez|ultim\\w*|ya",
        "pt": "anterior\\w*|antes|ja|ultim\\w*|alguma vez|previ\\w*", "it": "gia|precedent\\w*|prima|mai|ultim\\w*", "nl": "eerder\\w*|ooit|vorig\\w*|voormalig\\w*|laatst\\w*|al|reeds", "pl": "wczesniej\\w*|poprzedn\\w*|kiedykolwiek|ostatni\\w*|juz|byl\\w*", "hi": "पहले|पिछल\\w*|कभी|अंतिम|पूर्व", "hi-Latn": "pehle|pichl\\w*|kabhi|last"}),
    "future": (r"\bfuture\b", {"de": "zukunft\\w*|kunftig\\w*", "fr": "avenir|futur\\w*", "es": "futur\\w*", "pt": "futur\\w*", "it": "futur\\w*", "nl": "toekomst\\w*", "pl": "przyszl\\w*", "hi": "भविष्य", "hi-Latn": "future|aage"}),
    "at least": (r"\b(?:at least|minimum|min|more than|over|above|or more|older|greater|no less than)\b", {
        "de": "mindest\\w*|minimal\\w*|mehr als|oder mehr|alter|uber(?= \\d)", "fr": "au moins|minimum|minimal\\w*|plus de|ou plus|au minimum", "es": "al menos|como minimo|minim\\w*|mas de|o mas|mayor\\w*", "pt": "pelo menos|no minimo|minim\\w*|mais de|ou mais|maior\\w*",
        "it": "almeno|compiuto|minim\\w*|piu di|o piu|oltre|maggior\\w*", "nl": "minimaal|minimum|ten minste|minstens|meer dan|of meer|ouder", "pl": "co najmniej|minimum|minimaln\\w*|przynajmniej|ukoncz\\w*.{0,8} 18|powyzej|ponad|lub wiecej|wiecej niz", "hi": "कम से कम|से अधिक|या अधिक|न्यूनतम", "hi-Latn": "kam se kam|se zyada|minimum|se upar"}),
    "at most": (r"\b(?:less than|under|below|at most|maximum|max|up to|younger|fewer|no more than|within|until)\b", {
        "de": "hochst\\w*|maximal\\w*|weniger als|unter(?= \\d)|bis zu|bis(?= \\d)|junger|innerhalb", "fr": "au plus|maximum|maximal\\w*|moins de|jusqu a|dans les", "es": "como maximo|maxim\\w*|menos de|hasta|menor\\w*|dentro de", "pt": "no maximo|maxim\\w*|menos de|ate|menor\\w*|dentro de",
        "it": "al massimo|massim\\w*|meno di|fino a|entro|minoren\\w*", "nl": "maximaal|maximum|hoogstens|minder dan|tot|jonger|binnen", "pl": "maksymaln\\w*|maksimum|najwyzej|mniej niz|ponizej|w ciagu", "hi": "अधिकतम|से कम|तक", "hi-Latn": "se kam|maximum|tak"}),
    "or": (r"\bor\b", {"de": "oder|/|bzw", "fr": "ou", "es": "o|u", "pt": "ou", "it": "o|oppure", "nl": "of", "pl": "lub|albo|czy .+ czy", "hi": "या", "hi-Latn": "ya|or"}),
    "sponsorship": (r"\bsponsor\w*|\bvisas?\b", {"de": "\\w*sponsor\\w*|\\w*visum\\w*|\\w*visa\\w*", "fr": "\\w*sponsor\\w*|parrain\\w*|visas?", "es": "patrocin\\w*|visas?|visados?|sponsor\\w*", "pt": "patrocin\\w*|vistos?|sponsor\\w*", "it": "sponsor\\w*|visto|visti|visa", "nl": "\\w*sponsor\\w*|\\w*visum\\w*|visa", "pl": "sponsor\\w*|wiz\\w*", "hi": "वीजा|प्रायोज\\w*|स्पॉन्सर\\w*", "hi-Latn": "visa|sponsor\\w*"}),
    "consent": (r"\b(?:agree\w*|consent\w*|accept\w*|acknowledg\w*|privacy|terms|authori[sz]e|gdpr|declare|certify|confirm)\b", {
        "de": "einwillig\\w*|willige|stimme|zustimm\\w*|einverstanden|akzeptier\\w*|datenschutz\\w*|dsgvo|bestatig\\w*|versicher\\w*|erklare|nutzungsbedingungen|agb", "fr": "accept\\w*|consen\\w*|confidentialite|rgpd|declar\\w*|certifi\\w*|autoris\\w*|reconnai\\w*|confirm\\w*|conditions",
        "es": "acept\\w*|consent\\w*|consiento|privacidad|rgpd|declar\\w*|certific\\w*|autoriz\\w*|confirm\\w*|terminos", "pt": "aceit\\w*|consent\\w*|consinto|privacidade|lgpd|rgpd|declar\\w*|certific\\w*|autoriz\\w*|concord\\w*|confirm\\w*|termos",
        "it": "accett\\w*|consen\\w*|acconsent\\w*|privacy|gdpr|dichiar\\w*|certific\\w*|autorizz\\w*|conferm\\w*|termini", "nl": "akkoord|toestemming|privacy\\w*|avg|verklaar|bevestig\\w*|accepteer|voorwaarden|instem\\w*",
        "pl": "zgod\\w*|zgadzam|wyrazam|prywatnosci|rodo|oswiadcz\\w*|akceptuj\\w*|potwierdz\\w*|regulamin\\w*", "hi": "सहमत\\w*|गोपनीयता|स्वीकार\\w*|घोषणा|शर्त\\w*", "hi-Latn": "agree|sehmat|sahmat|consent|privacy|manzoor"}),
    # Whom or what the question is about. A translation that lost one of these asks for something else.
    "relative": (r"\b(?:spouse|husband|wife|partner|father|mother|parents?|relatives?|family(?! name)|child(?:ren)?|brother|sister|siblings?)\b", {
        "de": "partner\\w*|lebenspartner\\w*|ehefrau|ehemann|ehepartner\\w*|ehegatt\\w*|familie|vater|mutter|eltern|kind|kinder|bruder|schwester|geschwister|verwandt\\w*|angehorig\\w*", "fr": "conjoint\\w*|epou\\w*|mari|femme|partenaire|(?<!nom de )famille|pere|mere|parents?|enfants?|freres?|soeurs?|proches?",
        "es": "conyuge|espos\\w*|pareja|familia|familiar(es)?|padres?|madre|hij\\w*|herman\\w*|parientes?|parentesco", "pt": "conjuge|espos\\w*|parceir\\w*|companheir\\w*|familia|familiar(es)?|pai|mae|filh\\w*|irma\\w*|parente\\w*",
        "it": "coniuge|mogli\\w*|marito|partner|famiglia|familiar[ei]|padre|madre|figli\\w*|fratell\\w*|sorell\\w*|parent[ei]|genitor\\w*", "nl": "partner|echtgeno\\w*|vrouw|man|gezin|familie|familielid|familieleden|vader|moeder|ouders|kind|kinderen|broer|zus",
        "pl": "malzon\\w*|maz|meza|zona|zony|partner\\w*|rodzin\\w*|ojciec|ojca|matk\\w*|rodzic\\w*|dzieck\\w*|dzieci|brat|brata|siostr\\w*|krewn\\w*", "hi": "पति|पत्नी|जीवनसाथी|परिवार|पिता|माता|बच्च\\w*|भाई|बहन|रिश्तेदार\\w*", "hi-Latn": "pati|patni|wife|husband|spouse|partner|family|papa|pita|father|mata|mother|parents|bachche|bhai|behen|rishtedar\\w*"}),
    "birth": (r"\b(?:born|birth\w*)\b", {"de": "gebor\\w*|geburt\\w*", "fr": "naissance|nee|etes.vous ne", "es": "nacid[oa]|nacio|naciste|nacimiento", "pt": "nascid[oa]|nasceu|nascimento", "it": "nat[oa]|nascita", "nl": "geboren|geboorte\\w*", "pl": "urodz\\w*", "hi": "जन्म\\w*|पैदा", "hi-Latn": "janm\\w*|paida|birth|born|dob"}),
    "vehicle": (r"\b(?:cars?|vehicles?|trucks?|lorry|lorries|motorcycles?|motorbikes?|bikes?|two.wheeler|fork ?lift|hgv)\b", {
        "de": "autos?|kfz|pkw|lkw|\\w*fahrzeug\\w*|motorrad\\w*|\\w*stapler\\w*|\\w*wagen", "fr": "voitures?|vehicules?|camions?|motos?|poids lourds?|cariste|chariot|scooter", "es": "coches?|carros?|vehiculos?|camion\\w*|moto|motos|motocicleta\\w*|carretill\\w*", "pt": "carros?|veiculos?|caminh\\w*|camiao|motos?|motociclet\\w*|empilhadeira\\w*",
        "it": "auto|automobil\\w*|macchina|veicol\\w*|camion|moto|motociclet\\w*|muletto", "nl": "auto|voertuig\\w*|vrachtwagen\\w*|motor|motorfiets\\w*|heftruck\\w*", "pl": "samoch\\w*|pojazd\\w*|ciezarow\\w*|motocykl\\w*|wozek|wozk\\w*", "hi": "गाड़ी|गाडी|वाहन|कार|ट्रक|बाइक", "hi-Latn": "gaadi|gadi|car|bike|truck|vehicle"}),
    "category": (r"\b(?:categor(?:y|ies)|class(?:es)?|licen[cs]e [a-e]|[b-e] (?:driving |driver'?s )?licen[cs]e)\b", {"de": "\\w*klassen?|kategorien?|\\w*fuhrerschein [a-e]", "fr": "categories?|classes?|permis [a-e]", "es": "categorias?|clases?|(carne|carnet|permiso|licencia)( de conducir)? [a-e]", "pt": "categorias?|classes?", "it": "categori[ae]|class[ei]|patente [a-e]", "nl": "categorie\\w*|klassen?", "pl": "kategori\\w*|klas\\w*", "hi": "श्रेणी|वर्ग", "hi-Latn": "category|class"}),
    "passport": (r"\bpassports?\b", {"de": "\\w*reisep\\w*|pass", "fr": "pas+ep\\w*", "es": "pas+ap\\w*", "pt": "pas+ap\\w*", "it": "pas+ap\\w*", "nl": "pas+po\\w*", "pl": "pas+z?po\\w*", "hi": "पासपोर्ट", "hi-Latn": "pas+p\\w*"}),
    "driving license": (r"\bdriv(?:er|ers|ing)['’]?s? (?:licen[cs]e|permit)", {"de": "\\w*fuhrersch\\w*|fahrerl\\w*", "fr": "permis (de conduire|[a-e]|poids lourds?)", "es": "(carne|carnet|licencia|permiso) (de|para) (conducir|conduccion|manejo|manejar)",
        "pt": "cnh|carteira de motorista|carteira (nacional )?de habilitacao|carta de conducao|habilitacao", "it": "patent[ei]", "nl": "rijb\\w*", "pl": "praw\\w* jaz\\w*", "hi": "ड्राइविंग", "hi-Latn": "driv\\w*|dl"}),
    "notice": (r"(?<!privacy )(?<!legal )\bnotice\b", {"de": "(?!\\w*befrist)\\w*frist\\w*", "fr": "preavis", "es": "preaviso|aviso|antelacion", "pt": "aviso", "it": "preavviso", "nl": "opzeg\\w*", "pl": "wypowiedzeni\\w*", "hi": "नोटिस|सूचना", "hi-Latn": "notice"}),
}

# Words that deny without a negation: "Fehlt Ihnen ...?", "¿Está caducado ...?". English side first.
DENIAL = (r"\b(?:lack\w*|missing|invalid|void|expired|lapsed|revoked|withdrawn|suspended|cancell?ed|refus\w*|reject\w*|declin\w*|inexperienced|avoid\w*|lost|new to|novice|beginner|rarely|seldom|hardly|taken away|a minor|minors|underage)\b", {
    "de": "fehl(t|en)|mangel\\w*|ungultig\\w*|abgelaufen\\w*|verfallen|entzogen|widerrufen|verweiger\\w*|abgelehnt|ablehn\\w*|lehn(en|st|e)|unerfahren|verloren|vermied\\w*|vermeide\\w*|selten|kaum|anfanger\\w*|minderjahrig\\w*", "fr": "manqu\\w*|invalides?|perime\\w*|expire|expiree?s?|depourvu\\w*|retiree?|suspendu\\w*|revoque\\w*|refus\\w*|rejet\\w*|annulee?s?|perdue?s?|evite\\w*|novice|rarement|debutante?|mineure?s?|inexperimente\\w*",
    "es": "carec\\w*|faltan?|invalid[oa]s?|caducad\\w*|vencid\\w*|expirad\\w*|revocad\\w*|suspendid\\w*|retirad\\w*|rechaz\\w*|niega\\w*|anulad\\w*|cancelad\\w*|perdid\\w*|evita\\w*|novat[oa]|rara vez|apenas|principiante|menor de edad|inexpert\\w*", "pt": "carec\\w*|faltam?|invalid[oa]s?|vencid\\w*|expirad\\w*|caducad\\w*|revogad\\w*|suspens\\w*|cassad\\w*|recus\\w*|rejeit\\w*|retirad\\w*|cancelad\\w*|perdeu|perdid\\w*|evita\\w*|novat[oa]|raramente|iniciante|principiante|menor de idade|inexperiente",
    "it": "manca|mancano|priv[oa]|sprovvist\\w*|invalid[oaie]|scadut\\w*|revocat\\w*|sospes\\w*|rifiut\\w*|respint\\w*|ritirat\\w*|annullat\\w*|pers[oa]|evita\\w*|raramente|principiante|prime armi|minorenn[ei]|inespert\\w*", "nl": "ontbre\\w*|mist|verlopen|ongeldig\\w*|ingetrokken|geschorst|weiger\\w*|afgewezen|ingenomen|verloren|kwijt|vermijd\\w*|vermeden|zelden|nauwelijks|beginner|minderjarig\\w*|onervaren",
    "pl": "brak|brakuje|niewazn\\w*|uniewaznion\\w*|przetermin\\w*|wygas\\w*|cofniet\\w*|zawieszon\\w*|odmow\\w*|odmawia\\w*|odrzuc\\w*|odebran\\w*|strac\\w*|utrac\\w*|unika\\w*|rzadko|poczatkujac\\w*|niepelnoletni\\w*|nieletni\\w*|niedoswiadcz\\w*", "hi": "अमान्य|अवैध|समाप्त|रद्द|निरस्त|कमी|नाबालिग|इनकार|एक्सपायर", "hi-Latn": "expired?|khatam|khatm|radd|cancel|invalid|kami|mana|beginner|minor"})
# "Do you have ...?" needs a word of having in the original: "Votre permis a-t-il été annulé ?" has none.
HAVING = (r"^(?:do you (?:currently |already )?(?:have|hold|possess|own)\b(?! to\b)|are you in possession\b)", {
    "de": "habe|haben|hast|habt|besitz\\w*|verfug\\w*|vorhanden|inhaber\\w*", "fr": "avez|as|ai|possed\\w*|dispos\\w*|titulaire|deten\\w*", "es": "tiene|tienes|tengo|cuent[ao]s?|dispon\\w*|pose\\w*|titular|posesion",
    "pt": "tem|tens|tenho|possu\\w*|dispoes?|conta|titular|posse|portador\\w*", "it": "ha|hai|ho|possied\\w*|dispon\\w*|possesso|titolare", "nl": "heeft|heb|hebt|bezit\\w*|beschik\\w*|houder", "pl": "masz|mam|ma|posiad\\w*|dyspon\\w*",
    "hi": "पास|अनुभव|रखते", "hi-Latn": "paas|pas|hai|h|rakhte|experience|exp"})
# Named in the original, so the English text must show it too; the other way round it may be a free translation.
KEPT = {
    "ago": (r"\b(?:ago|last|since|before|previous\w*|earlier|former\w*|ever|already|prior|first)\b", {"de": "vor wie viel\\w*", "fr": "il y a combien", "es": "hace cuanto", "pt": "atras", "it": "fa", "nl": "geleden", "pl": "temu", "hi": "पहले", "hi-Latn": "pehle"}),
    "required": (r"\b(?:requir\w*|need\w*|necessary|must|mandatory|demand\w*)\b", {"de": "erforder\\w*|verlang\\w*|benotig\\w*", "fr": "exig\\w*|requi[st]\\w*", "es": "exig\\w*|requer\\w*|requier\\w*", "pt": "exig\\w*|requer\\w*", "it": "richied\\w*|richiest\\w*", "nl": "vereis\\w*",
        "pl": "wymaga\\w*", "hi": "आवश्यक|जरूरी", "hi-Latn": "zaroori|jaruri|required"}),
    "wants": (r"\b(?:want\w*|wish\w*|like|desir\w*|prefer\w*|willing\w*|plan\w*|intend\w*|expect\w*|looking|interested)\b", {"de": "mochten|mochtest|wollen|willst", "fr": "voulez|veux|souhait\\w*", "es": "quiere|quieres|desea\\w*", "pt": "quer|queres|deseja\\w*",
        "it": "vuole|vuoi|vorre\\w*|desidera\\w*", "nl": "wilt|wil", "pl": "chcesz|chce|chcial\\w*", "hi": "चाहते|चाहेंगे|चाहती", "hi-Latn": "chahte|chahti|chahoge|chahenge"}),
    "employer": (r"\b(?:employers?|compan(?:y|ies)|organi[sz]ations?|firms?)\b", {
        "de": "\\w*arbeitgeber\\w*", "fr": "employeurs?", "es": "empleador\\w*", "pt": "empregador\\w*", "it": "datore di lavoro|datori di lavoro", "nl": "werkgever\\w*", "pl": "pracodawc\\w*", "hi": "नियोक्ता", "hi-Latn": "employer|company"}),
    "team": (r"\b(?:team\w*|people|persons|staff|employees)\b", {"de": "team\\w*|mannschaft\\w*", "fr": "equipes?", "es": "equipos?", "pt": "equipes?|equipas?|times?", "it": "team|squadr\\w*", "nl": "team\\w*|ploeg", "pl": "zespo\\w*", "hi": "टीम", "hi-Latn": "team"}),
}
# Consent, work authorization and protected facts. When the English text shows none of them, the translation lost what
# keeps such a question away from a model and from answers to other questions.
SENSITIVE = {
    "de": "arbeitserlaubnis\\w*|arbeitsgenehmigung\\w*|aufenthalts\\w*|arbeitsberechtig\\w*|staatsangehorig\\w*|staatsburger\\w*|\\w*visum\\w*|visa\\w*|\\w*behinder\\w*|religio\\w*|konfession\\w*|ethni\\w*|geschlecht\\w*|schwanger\\w*|vorstraf\\w*|vorbestraft|familienstand|verheiratet|krankheit\\w*|gewerkschaft\\w*|einwillig\\w*|willige|einverstanden|datenschutz\\w*",
    "fr": "(permis|autorisation) de (travail|travailler|sejour)|visas?|nationalite|citoyen\\w*|handicap\\w*|rqth|religi\\w*|ethni\\w*|enceinte|casier|condamn\\w*|mariee?|situation (familiale|matrimoniale)|maladies?|syndica\\w*|consen\\w*|sexe",
    "es": "(permiso|autorizacion) (de|para) (trabaj\\w*|residencia)|visas?|visados?|nacionalidad|ciudadan\\w*|discapac\\w*|minusval\\w*|religi\\w*|etnia|etnic\\w*|embaraz\\w*|antecedentes penales|condenad\\w*|estado civil|casad[oa]|enfermedad\\w*|sindica\\w*|consent\\w*|consiento|sexo|genero",
    "pt": "(autorizacao|permissao) (de|para) (trabalh\\w*|residencia)|vistos?|nacionalidade|cidadan\\w*|deficien\\w*|pcd|religi\\w*|etnia|etnic\\w*|raca|gravid\\w*|antecedentes criminais|condenad\\w*|estado civil|casad[oa]|doencas?|sindica\\w*|consent\\w*|consinto|sexo|genero",
    "it": "permesso di (lavoro|soggiorno)|visto|visti|nazionalita|cittadin\\w*|disabil\\w*|invalidita|categori[ae] protett[ae]|religio\\w*|etni\\w*|incinta|precedenti penali|condannat\\w*|stato civile|sposat\\w*|malatti\\w*|sindaca\\w*|consen\\w*|acconsent\\w*|sesso",
    "nl": "werkvergunning\\w*|verblijfs\\w*|\\w*visum\\w*|nationaliteit\\w*|staatsburger\\w*|handicap\\w*|\\w*beperking\\w*|religi\\w*|geloof\\w*|etni\\w*|zwanger\\w*|strafblad|veroordeeld|burgerlijke staat|getrouwd|gehuwd|ziekte\\w*|vakbond\\w*|toestemming|geslacht",
    "pl": "pozwoleni\\w* na prac\\w*|wiz[aye]|wizow\\w*|obywatel\\w*|narodowos\\w*|niepelnospraw\\w*|religi\\w*|wyznani\\w*|etnicz\\w*|ciaz[ay]|\\w*karan[aey]?|stan cywilny|zonat\\w*|zamezn\\w*|chorob\\w*|zwiazk\\w* zawodow\\w*|zgod\\w*|zgadzam|plec|plci",
    "hi": "वीजा|वर्क परमिट|नागरिक\\w*|राष्ट्रीयता|विकलांग\\w*|दिव्यांग\\w*|धर्म|जाति|गर्भवती|आपराधिक|वैवाहिक|विवाहित|सहमत\\w*|लिंग",
    "hi-Latn": "visa|work permit|citizen\\w*|nagrik\\w*|viklang\\w*|disab\\w*|dharm|religion|jaati|jati|caste|pregnant|criminal|shaadi|shadi|married|sehmat|sahmat|agree|gender",
}
# "... ya nahi?", "... oder nicht?" at the end asks for a yes or a no and denies nothing.
OR_NOT = "oder nicht|ou non|ou pas|o no|o meno|ou nao|of niet|czy nie|lub nie|ya nahin?|ya nhi|ki nahin?|या नहीं|या नही|कि नहीं|or not"

# Words that look like an English word and mean something else -> the English word that shows a wrong translation.
FALSE_FRIENDS = {
    "de": {"promotion": "promotions?|promoted", "praktikum\\w*|praktika": "practices?|practicals?", "gymnasium": "gym\\w*", "chef\\w*": "chefs?", "eventuell\\w*": "eventual\\w*", "handy\\w*": "handy", "\\w*noten?": "notes?", "wie": "^who", "wo": "^who", "wer": "^where", "aktuell\\w*": "actual\\w*"},
    "fr": {"stages?|stagiaires?": "stages?", "licences?": "licen[cs]es?", "formations?": "formations?", "locations?": "locations?", "actuel\\w*": "actual\\w*", "eventuel\\w*": "eventual\\w*", "college": "college", "demand(e|es|er|ez)": "demand\\w*"},
    "es": {"colegio": "college", "carrera(?! profesional)": "careers?|race", "embarazad\\w*": "embarrass\\w*|employed", "actual\\w*": "actual|actually", "asist(e|io|ir|ido)": "assist\\w*", "pretend\\w*|pretensi\\w*": "pretend\\w*|pretension\\w*", "oficio": "office|official", "exito": "exit", "eventual\\w*": "eventual\\w*", "practicas": "practices?", "compromiso": "compromise\\w*"},
    "pt": {"colegio": "college", "oficio": "office|official", "pretend\\w*|pretens\\w*": "pretend\\w*|pretension\\w*", "atual\\w*|actual\\w*": "actual|actually", "assist(e|iu|ir)": "assist\\w*", "parentes?": "parents?", "eventual\\w*": "eventual\\w*", "data (de|do|da)": "data", "estagi\\w*": "stages?", "compromisso": "compromise\\w*"},
    "it": {"parent[ei]": "parents?", "patent[ei]": "patents?", "firma": "firms?|compan(?:y|ies)", "attual\\w*": "actual|actually", "data (di|della|del)": "data", "stage": "stages?", "eventual\\w*": "eventual\\w*", "camera": "camera"},
    "nl": {"stages?": "stages?", "wie": "^how", "eventue\\w*": "eventual\\w*", "actue\\w*": "actual|actually", "chef": "chef", "rente": "rent"},
    "pl": {"aktualn\\w*": "actual|actually", "ewentualn\\w*": "eventual\\w*", "praktyk\\w*": "practices?", "gimnazj\\w*": "gym\\w*", "dat[ay]": "data", "szef\\w*": "chef"},
    "hi": {}, "hi-Latn": {},
}

# Fixed expressions that contain a word of FACTS in another sense: "aviso previo" is a notice period, not something past.
FIXED = {"fr": "au plus tot|au plus vite", "es": "aviso previo|previo aviso", "pt": "aviso previo|previo aviso", "it": "prima data( utile| possibile)?|prima possibile"}
# "Already" in "how long have you already worked with ..." is not another time than "have you worked".
ALREADY = {"de": "bereits|schon", "fr": "deja", "es": "ya", "pt": "ja", "it": "gia", "nl": "al|reeds", "pl": "juz"}
# "accept" in a question about conditions of work ("Aceita trabalhar a noite?") asks for willingness.
WILLING = {"de": "akzeptieren sie|akzeptierst du", "fr": "accept(ez|eriez) vous|accept(es|erais) tu", "es": "acepta(s|ria|rias)?", "pt": "aceita(ria)?", "it": "accett(a|i|erebbe|eresti)"}
# "willing to accept a contract": the verb is part of the willingness and no consent.
ACCEPTING = {"de": "anzunehmen|annehmen|(zu )?akzeptieren", "fr": "accepter", "es": "aceptar", "pt": "aceitar", "it": "accettare", "nl": "accepteren|aanvaarden", "pl": "przyjac|zaakceptowac"}
# "Why do you want to change?": a wish to do something, no expected or desired thing.
WANTING = {"de": "mochten|mochtest", "fr": "souhait(ez|es|eriez|erais)", "es": "dese(a|as|aria|arias)", "pt": "desej(a|as|aria)", "it": "desidera|desideri", "nl": "graag|zou willen", "pl": "chcial\\w*"}
# The days from Monday to Friday, which hold a word for "week" or "day" and are no unit of time.
WEEKDAY = {"de": "werktag\\w*|wochentag\\w*|arbeitstag\\w*|unter der woche", "fr": "en semaine|jours? (de semaine|ouvres?|ouvrables?)", "es": "entre semana|dias? (laborables?|habiles?)", "pt": "dias? uteis|dia util|durante a semana",
           "it": "giorn[oi] ferial[ei]|giorn[oi] lavorativ[oi]|in settimana", "nl": "doordeweeks|werkdag\\w*", "pl": "dni robocz\\w*|dzien roboczy"}
# A clause named with a "non" is a thing one is bound by, and no denial: "clause de non-concurrence", "non-compete agreement".
NON_NOUN = {"fr": "non[ -](concurrence|sollicitation|divulgation)", "it": "(non|di non)[ -](concorrenza|divulgazione)", "es": "no[ -](competencia|competir|divulgacion|concurrencia)", "pt": "nao[ -](concorrencia|divulgacao|aliciamento)"}
# Adjectives of the same root as "to authorize": being authorized is a fact about the candidate, not his consent.
AUTHORIZED = {"fr": "autorise(?:e|s|es)?|autorisation", "es": "autorizad[oa]s?|autorizacion", "pt": "autorizad[oa]s?|autorizacao", "it": "autorizzat[oaie]|autorizzazione"}

AND_OR = {"de": ("und sowie", "oder bzw"), "fr": ("et", "ou"), "es": ("y e", "o u"), "pt": ("e", "ou"), "it": ("e ed", "o oppure od"), "nl": ("en", "of"), "pl": ("i oraz a", "lub albo"),
          "hi": ("और एवं तथा", "या"), "hi-Latn": ("aur and", "ya or"), "en": ("and", "or")}
FOREIGN_SKILLS = {
    "de": {"vertrieb": "sales", "buchhaltung": "accounting", "projektmanagement": "project management", "softwareentwicklung": "software development", "webentwicklung": "web development", "maschinelles lernen": "machine learning", "datenanalyse": "data analysis", "netzwerktechnik": "networking", "kundenservice": "customer service", "virtualisierung": "virtualization"},
    "fr": {"gestion de projet": "project management", "developpement logiciel": "software development", "developpement web": "web development", "apprentissage automatique": "machine learning", "comptabilite": "accounting", "vente": "sales", "ventes": "sales", "analyse de donnees": "data analysis", "service client": "customer service", "virtualisation": "virtualization"},
    "es": {"gestion de proyectos": "project management", "desarrollo de software": "software development", "desarrollo web": "web development", "aprendizaje automatico": "machine learning", "contabilidad": "accounting", "ventas": "sales", "analisis de datos": "data analysis", "atencion al cliente": "customer service", "virtualizacion": "virtualization"},
    "pt": {"gestao de projetos": "project management", "gerenciamento de projetos": "project management", "desenvolvimento de software": "software development", "desenvolvimento web": "web development", "aprendizado de maquina": "machine learning", "contabilidade": "accounting", "vendas": "sales", "analise de dados": "data analysis", "atendimento ao cliente": "customer service", "virtualizacao": "virtualization"},
    "it": {"gestione progetti": "project management", "gestione di progetti": "project management", "sviluppo software": "software development", "sviluppo web": "web development", "contabilita": "accounting", "vendite": "sales", "analisi dei dati": "data analysis", "servizio clienti": "customer service", "virtualizzazione": "virtualization"},
    "nl": {"projectmanagement": "project management", "softwareontwikkeling": "software development", "webontwikkeling": "web development", "boekhouding": "accounting", "verkoop": "sales", "data analyse": "data analysis", "klantenservice": "customer service", "virtualisatie": "virtualization"},
    "pl": {"zarzadzanie projektami": "project management", "zarzadzaniu projektami": "project management", "ksiegowosc": "accounting", "sprzedaz": "sales", "sprzedazy": "sales", "wirtualizacja": "virtualization", "uczenie maszynowe": "machine learning", "tworzenie oprogramowania": "software development"},
    "hi": {"जावा": "java", "पायथन": "python", "डॉकर": "docker", "कुबेरनेट्स": "kubernetes", "लिनक्स": "linux", "बिक्री": "sales", "लेखांकन": "accounting"}, "hi-Latn": {},
}
PAY = {  # what a salary question adds; every part must be known because period, gross/net and currency change the answer
    "brutto": "gross", "brut": "gross", "bruto": "gross", "bruta": "gross", "bruts": "gross", "lordo": "gross", "lorda": "gross", "brute": "gross", "netto": "net", "net": "net", "neto": "net", "liquido": "net", "nets": "net",
    "pro jahr": "per year", "jahrlich": "per year", "im jahr": "per year", "p a": "per year", "par an": "per year", "annuel": "per year", "annuelles": "per year", "annuel brut": "gross, per year", "brut annuel": "gross, per year", "anual": "per year", "anuales": "per year", "al ano": "per year",
    "por ano": "per year", "annuo": "per year", "annua": "per year", "all anno": "per year", "per jaar": "per year", "rocznie": "per year", "roczne": "per year", "bruto anual": "gross, per year", "annuo lordo": "gross, per year", "lordo annuo": "gross, per year",
    "pro monat": "per month", "monatlich": "per month", "im monat": "per month", "par mois": "per month", "mensuel": "per month", "mensual": "per month", "al mes": "per month", "por mes": "per month", "mensal": "per month", "mensile": "per month", "al mese": "per month", "per maand": "per month", "miesiecznie": "per month", "miesieczne": "per month",
    "pro stunde": "per hour", "par heure": "per hour", "por hora": "per hour", "per uur": "per hour", "all ora": "per hour", "na godzine": "per hour",
    "jahr": "per year", "an": "per year", "ano": "per year", "anno": "per year", "jaar": "per year", "rok": "per year", "monat": "per month", "mois": "per month", "mes": "per month", "mese": "per month", "maand": "per month", "miesiac": "per month",
    "eur": "EUR", "€": "EUR", "euro": "EUR", "euros": "EUR", "in eur": "EUR", "in euro": "EUR", "en euros": "EUR", "en eur": "EUR", "lpa": "LPA", "in lpa": "LPA", "em euros": "EUR", "pln": "PLN", "zl": "PLN", "chf": "CHF", "usd": "USD", "$": "USD", "brl": "BRL", "r$": "BRL", "inr": "INR", "gbp": "GBP", "£": "GBP",
}
LANGUAGE_NAMES = {
    "English": "englisch englische englischen anglais ingles inglese engels engelse angielski angielskiego angielsku अंग्रेजी angrezi english",
    "German": "deutsch deutsche deutschen allemand aleman alemao tedesco duits duitse niemiecki niemieckiego niemiecku जर्मन german",
    "French": "franzosisch franzosische francais frances francese frans franse francuski francuskiego francusku फ्रेंच french",
    "Spanish": "spanisch spanische espagnol espanol espanhol spagnolo spaans spaanse hiszpanski hiszpanskiego hiszpansku स्पेनिश spanish",
    "Portuguese": "portugiesisch portugais portugues portoghese portugees portugalski portugalskiego portuguese",
    "Italian": "italienisch italien italiano italiaans wloski wloskiego wlosku italian", "Dutch": "niederlandisch neerlandais holandes neerlandes olandese nederlands nederlandse niderlandzki niderlandzkiego dutch",
    "Polish": "polnisch polonais polaco polones polacco pools poolse polski polskiego polsku polish", "Hindi": "hindi हिंदी हिन्दी", "Marathi": "marathi मराठी",
}
# Forms of country names that the CLDR list of locale_options does not hold (Polish cases, Hindi, short names).
COUNTRY_FORMS = {
    "Germany": "niemcy niemczech niemiec brd जर्मनी", "Poland": "polska polsce पोलैंड", "India": "indie indiach indii भारत hindustan", "France": "francja francji फ्रांस", "Spain": "hiszpania hiszpanii",
    "Italy": "wlochy wloszech wloch", "Netherlands": "holandia holandii niderlandy niderlandach holland hollande holanda olanda", "Austria": "austrii", "Switzerland": "szwajcaria szwajcarii", "Portugal": "portugalia portugalii",
    "United Kingdom": "wielka_brytania wielkiej_brytanii uk gran_bretagna gran_bretana grande_bretagne gra_bretanha grossbritannien यूके ब्रिटेन", "United States": "usa us stany_zjednoczone stanach_zjednoczonych etats_unis estados_unidos eeuu ee_uu eua stati_uniti vereinigte_staaten vereinigten_staaten verenigde_staten vs अमेरिका america",
    "European Union": "eu ue europaische_union europaischen_union union_europeenne union_europea uniao_europeia unione_europea europese_unie unia_europejska unii_europejskiej", "Canada": "kanada kanadzie", "Czechia": "czechy czechach", "Belgium": "belgia belgii", "Sweden": "szwecja szwecji", "Ireland": "irlandia irlandii",
}
CITY_FORMS = {"munchen": "Munich", "monachium": "Munich", "munich": "Munich", "munique": "Munich", "monachio": "Munich", "monaco di baviera": "Munich", "koln": "Cologne", "wien": "Vienna", "vienne": "Vienna", "viena": "Vienna", "warschau": "Warsaw", "warszawa": "Warsaw", "warszawie": "Warsaw", "warszawy": "Warsaw", "varsovie": "Warsaw",
              "krakow": "Krakow", "krakowie": "Krakow", "krakowa": "Krakow", "berlinie": "Berlin", "berlina": "Berlin", "berlino": "Berlin", "londres": "London", "londra": "London", "londyn": "London", "londynie": "London", "londynu": "London", "londen": "London",
              "parigi": "Paris", "parijs": "Paris", "paryz": "Paris", "mailand": "Milan", "milano": "Milan", "milan": "Milan", "roma": "Rome", "rom": "Rome", "lisboa": "Lisbon", "lisbonne": "Lisbon", "lissabon": "Lisbon", "bruxelles": "Brussels", "brussel": "Brussels", "brussel s": "Brussels",
              "genf": "Geneva", "geneve": "Geneva", "zurich": "Zurich", "bangalore": "Bangalore", "bengaluru": "Bangalore", "blr": "Bangalore", "bombay": "Mumbai", "den haag": "The Hague", "praga": "Prague", "prag": "Prague"}

# What single words of application questions can mean, "foreign words = English words; ...", beyond the words of PHRASES. A model's
# translation answers from a stored fact only when every word of the original is found in it (question_canonical.unproven).
GLOSS = {
    "de": "schatze schatzen einschatzen = rate assess evaluate; englischkenntnisse = english knowledge skills level; staatsangehorigkeit = citizenship nationality; mitgliedstaat mitgliedstaates mitgliedstaaten = member state; schaltschrank schaltschranke schaltschranken = control cabinet cabinets; verdrahten verdrahtet verdrahtung = wire wired wiring; ausbildungsberuf lehrberuf = trained trade occupation apprenticeship; wechseln wechsel wechselst = change switch move; unterliegen unterliegst = subject bound; verhandelbar = negotiable; nebenbeschaftigung nebentatigkeit nebenjob nebenerwerb zweitjob = second side secondary other additional; ersthelfer ersthelferschein ersthelferin = aid; ort = site place location; vor = site before ago; verfugbar = available; deutsch deutschkenntnisse = german; franzosisch = french; spanisch = spanish; italienisch = italian; heben tragen = lift carry; lage = able position; muttersprache = native mother tongue language; personen person = people persons person; viele = many; weitere weiterer weiteren weiteres = other further additional another; bezahlte bezahlter bezahlten entgeltliche vergutete = paid; vertrag vertrages = contract; anzunehmen annehmen akzeptieren = accept; befristeten befristeter befristete = fixed term temporary; angebote jobangebote stellenangebote = offers; wettbewerbsverbot = compete competition; gebunden = bound; fahrzeug auto wagen = vehicle car; lucke lucken = gap gaps; internetverbindung = internet connection; stabile stabil = stable reliable; stelle = position job; liebstes liebste lieblings bevorzugtes = favourite favorite like most preferred; werkzeug werkzeuge = tool tools; umgesetzt = implemented delivered; projekte projekt = projects project; gearbeitet arbeitet = worked work working; kunden = customers clients; betreut = looked supported served; gerne gern mogen magst = like enjoy; grosste grosster grosstes = greatest biggest; erfolg = achievement success; besten beste = best; seit = since; abschluss abschlusses = degree graduation graduate qualification diploma education; ausbildung = education training apprenticeship; gemacht erworben erlangt = obtained graduate graduated completed made; art = type kind; beschaftigung = employment job; "
          "beschreiben beschreibe = describe; server servern = servers server; team teams = team; geleitet leiten gefuhrt fuhren = led lead leading managed manage; dienstreisen geschaftsreisen reisen reise = travel trips trip; kontaktieren = contact; durfen durft = may can allowed; drogentest = drug test; "
          "bewerbung = application apply; buro = office; konnen konnten kannst = can able could; ansassig wohnhaft wohnen wohnst wohnort wohnsitz = located live based residence reside city; einem = a; drei = three; zwei = two; "
          "fruhestmoglich fruhestmoglicher fruhester = earliest soonest; eintrittstermin eintrittsdatum startdatum starttermin = start date joining; volljahrig = legal age adult 18; umzug umziehen umzuziehen wohnortwechsel = relocate relocation move moving; "
          "schwerbehinderung = disability; referenz referenzen referenzperson = reference; notfallkontakt = emergency; vorgesetzter vorgesetzten vorgesetzte = manager supervisor; mitarbeiter mitarbeitern = employees staff people; verantwortlich verantwortung = responsible responsibility; "
          "gehalt gehaltsvorstellung lohn = salary pay; kenntnisse = knowledge skills proficiency level; eigenen eigenes eigene eigener = own; nachtschicht nachtschichten = night shift shifts; schicht schichten schichtarbeit = shift shifts; ausland = abroad outside; "
          "rauchen raucher = smoke smoker; starken = strengths; schwachen = weaknesses; hobbys hobby = hobby hobbies; verwendet genutzt benutzt eingesetzt = used use; welchem welcher welches welchen = which what; vorname = first given; nachname familienname = last surname family; "
          "studiert studium studienfach = study studied field major; nennen angeben = name state; stadt ort = city town place; gultig gultigen gultige = valid; berufserfahrung = experience",
    "fr": "presentez presenter = introduce; quelques = few some; lignes ligne = lines line; maitrisez maitriser maitrises = master command proficient proficiency know; etablissement etablissements = school institution establishment; negociable negociables = negotiable; mode = way mode type; membre membres = member members; activite activites = work activity activities job employment; cdd = fixed temporary; cdi = permanent; disponible disponibles = available; paie = payroll pay; etablissez etablir = prepare issue draw; maternelle = native mother tongue; personnel personnelle = own personal; logiciel logiciels = software; comptabilite = accounting; connaissez connaitre = know; mieux = best; autre autres = other another; offre offres = offer offers; contrat contrats = contract; duree = term duration; determinee = fixed term; liee lie soumis soumise tenu tenue = bound subject; concurrence = compete competition; remunere remuneree = paid; soulever porter = lift carry; titulaire = hold holder have; vehicule voiture = vehicle car; conduire = driving drive; embauche = hire employment; trou trous interruption interruptions = gap gaps; stable = stable; connexion = connection; outil outils = tool tools; deploiement = deployment; favori favorite prefere preferee = favourite favorite preferred like most; livre = book; projet projets = project projects; plus = most greatest; grande grand = greatest biggest large; reussite = achievement success; travaille = worked work; meilleur meilleure = best; aimez aimes = like; demande = request; clients client = customers clients; depuis = since; diplome diplomes = degree diploma qualification; baccalaureat bac = high school baccalaureate; hors etranger = outside abroad; cours = progress ongoing course; entretien entretiens = interview interviewed; passe = had taken past interviewed; postule postuler candidature = applied apply application; "
          "urgence = emergency; reference referent = reference; responsable = manager supervisor responsible; hierarchique = line manager; jeune fille = maiden; naissance = birth; personne personnes = people persons person; encadre encadree encadrees encadres dirige gere = managed manage led supervised; "
          "utilise utiliser = used use using; point points = points strengths; fort forts forte = strong strengths; faible faibles = weak weaknesses; pouvez pouvoir peux = can able could; demenager demenagement mobilite = relocate relocation move mobility; permis = permit licence license; "
          "besoin = need require; sejour = residence stay; titre = title permit; chez = us with at; professionnel professionnelle professionnelles = professional work; experience = experience; fumeur fumez = smoke smoker; langues langue = languages language; anglais = english; ville = city town; "
          "pays = country; ecole universite = school university; annee = year; diplome obtenu obtenue = obtained graduated; propre = own; voyager deplacements deplacement = travel trips; nuit = night; equipe = team shift; loisirs hobbies = hobbies hobby; possible = possible; debut = start; "
          "adresse = address; telephone portable = phone mobile number; numero = number; prenom = first given; nom = name last; salaire remuneration = salary pay; souhaite souhaitee = desired expected; courriel mail mel = email; nombre = number many; contact = contact; maitrise = proficiency level command; niveau = level",
    "es": "posicion puesto vacante = position role job vacancy; tiempo = time; lengua = language tongue; materna = native mother; carne carnet = licence license card; carretillero carretilla = forklift; cuantas cuantos cuanta cuanto numero = many number much; ha han = have has; tenido = had have managed; cargo = managed charge responsible supervised position; otro otra otros otras = other another; remunerado remunerada = paid; oferta ofertas = offer offers; contrato = contract; temporal = temporary fixed term; competencia = compete competition; levantar = lift; dispone posee = have own possess hold; laguna lagunas = gap gaps; conexion = connection; estable = stable; herramienta herramientas = tool tools; favorita favorito preferida = favourite favorite preferred; libro = book; proyecto proyectos = project projects; mayor = greatest biggest; logro = achievement; mejor = best; gusta = like; clientes cliente = customers clients; conferencias = conferences; asistio = attend attended; trabajado = worked; trabaja trabajas trabajar trabajo empleo = work working job employment employed; fumador fumadora fuma fumas = smoke smoker; persona personas = person people; referencia referencias = reference references; solicitado solicitud = applied apply application; estudios titulacion titulo = degree studies education qualification; "
          "curso = progress course; estudio estudiaste estudio estudiado = studied study; ha has he = have has; propio propia = own; viajar viajes = travel trips; mudarse mudarte trasladarse reubicarse = relocate move; noche nocturno nocturnos = night; turno turnos = shift shifts; equipo = team; "
          "dirigido liderado gestionado = led managed; usado utilizado = used; ciudad = city; pais = country; vive vives reside = live reside residence; nivel = level proficiency; ingles = english; fuertes fortalezas = strengths strong; debilidades = weaknesses; aficiones pasatiempos = hobbies; urgencia emergencia = emergency; "
          "contacto = contact; jefe supervisor = manager supervisor; temprana antes = earliest early; posible = possible; incorporacion incorporarse inicio = start joining join; fecha = date; graduacion graduado graduaste = graduation graduate graduated; telefono movil = phone mobile; salario sueldo = salary; describa = describe; vehiculo = vehicle; "
          "empresa = company employer; disponible disponibilidad = available availability start",
    "pt": "posicao cargo vaga = position role job vacancy; localizada localizado situada situado = located based; disponibilidade disponivel = available availability; ferramenta ferramentas = tool tools; favorita favorito preferida = favourite favorite preferred; livro = book; projeto projetos = project projects; maior = greatest biggest; conquista realizacao = achievement; melhor = best; gosta = like; clientes cliente = customers clients; trabalhou = worked; estudou estudei estudar = studied study; onde = where which; formacao diploma curso = degree education course qualification; andamento = progress; referencia = reference; emergencia = emergency; contato contacto = contact; gerente chefe = manager; candidatou candidatura = applied application apply; "
          "entrevista = interview; exp experiencia = experience; inicio = start; proxima cedo = earliest next soonest; possivel = possible; data = date; mudar mudanca realocar = relocate move; viajar viagens = travel trips; noite madrugada noturno = night; turno turnos = shift shifts; equipe equipa = team; liderou geriu gerenciou = led managed; "
          "usou utilizou = used; cidade = city; pais = country; mora vive reside = live reside residence; nivel = level proficiency; ingles = english; fuma fumante = smoke smoker; proprio propria = own; pessoas = people; telefone celular = phone mobile; salario = salary; fortes = strengths strong; conclusao formatura formou = graduation graduate graduated completion; trabalha trabalho emprego = work job employment; descreva = describe",
    "it": "strumento strumenti = tool tools; preferito preferita = favourite favorite preferred; libro = book; progetto progetti = project projects; maggiore piu grande = greatest biggest most; successo traguardo = achievement success; migliore = best; piace = like; clienti cliente = customers clients; lavorato = worked; titolo = title qualification degree; studio studi = education educational study studies; esperienza = experience; referenza referenze = reference; emergenza = emergency; responsabile = manager supervisor responsible; candidato candidatura = applied application candidate; colloquio = interview; corso = progress course; "
          "trasferirsi trasferirti trasferimento = relocate relocation move; disposto disposta = willing ready; viaggiare viaggi trasferte = travel trips; notte notturno notturni = night; turno turni = shift shifts; inizio = start; data = date; possibile = possible; citta = city; paese = country; vive vivi risiede residenza = live reside residence; "
          "livello = level proficiency; inglese = english; fuma fumatore = smoke smoker; proprio propria = own; persone = people; gestito guidato coordinato = managed led; usato utilizzato = used; telefono cellulare = phone mobile; stipendio retribuzione = salary; laurea laureato = degree graduation graduated; lavora lavoro = work job; hobby = hobbies hobby; forza = strengths; descriva = describe; "
          "anno = year; conseguimento conseguito = obtained graduation graduated completed",
    "nl": "gereedschap hulpmiddel = tool; favoriete liefste = favourite favorite; boek = book; project projecten = project projects; grootste = greatest biggest; prestatie = achievement; beste = best; leukste = like most; klanten = customers clients; gewerkt = worked; referentie referent = reference; noodgeval noodcontact = emergency; leidinggevende manager = manager supervisor; naam = name; telefoonnummer = phone number; opleiding diploma = education degree qualification diploma; opleidingsniveau = education level; behaald afgerond = obtained completed graduated; gestudeerd studie = studied study; "
          "vroegst vroegste = earliest soonest; mogelijke mogelijk = possible; startdatum ingangsdatum = start date; ervaring werkervaring = experience work; gesolliciteerd sollicitatie = applied application; sollicitatiegesprek = interview; verhuizen = relocate move; reizen = travel; nacht nachtdienst nachtdiensten = night shift shifts; ploegendienst = shift shifts; team = team; "
          "geleid aangestuurd = led managed; gebruikt = used; stad woonplaats = city residence town; woont = live; land = country; niveau = level; engels = english; rookt roker = smoke smoker; eigen = own; mensen medewerkers = people employees; salaris = salary; hobby's hobbys = hobbies; sterke = strong strengths; rijbewijs = licence license driving; geldig = valid; bezit = have own possession hold; werkt = work; waar = where",
    "pl": "narzedzie narzedzia = tool tools; wdrozen wdrozenia wdrozeniowe = deployment deployments; najbardziej = most best; lubisz lubi = like; ulubione ulubiony ulubiona = favourite favorite; ksiazke ksiazka = book; opisac opisz = describe; najwieksze najwiekszy = greatest biggest; osiagniecie osiagniecia = achievement achievements; zawodowe zawodowy zawodowa = professional work; projekt projekty = project projects; klientow klienci = customers clients; pracowales = worked; najlepszy = best; osoby osob = person people; kontaktowej kontaktowa kontakt = contact; referencyjnej referencje = reference; przelozony przelozonego = manager supervisor; hobby = hobby hobbies; opisz = describe; serwerami serwery = servers; wlasny wlasna wlasne = own; pracownikiem pracownik = employee employed; najwczesniejsza najwczesniejszy = earliest; "
          "mozliwa mozliwy = possible; data = date; rozpoczecia = start; ukonczenia ukonczone ukonczyles = graduation completed graduate graduated; studiow studia = studies graduation university degree; wyksztalcenie = education; miasto miescie miasta = city; kraj kraju = country; mieszkasz zamieszkania = live residence; "
          "lacznie laczne laczny = total overall; doswiadczenia doswiadczenie = experience; podroze podrozy = travel; sluzbowe sluzbowych = business work; nocne nocnych nocna = night; zmiany zmianach zmianowym = shift shifts; przeprowadzki przeprowadzke relokacji = relocate relocation; zespol zespolem = team; "
          "kierowales zarzadzales = managed led; uzywales korzystales = used; poziom = level; angielskiego angielski = english; palisz = smoke; wynagrodzenie pensja = salary; aplikowales = applied; rozmowa rozmowe = interview; telefon telefonu numer = phone number; umiejetnosci = skills; mocne = strong strengths; strony = points sides strengths; pracujesz = work",
    "hi": "तुरंत तत्काल = immediately immediate now; वर्णन = describe; सर्वर = server servers; अनुभव = experience; कुल = total overall; शहर = city; देश = country; काम कार्य = work job; शुरू = start; तिथि तारीख = date; शीघ्र जल्दी = earliest soonest soon; संभावित संभव = possible; वेतन पगार = salary; रात = night; शिफ्ट पाली = shift shifts; यात्रा = travel; टीम = team; स्तर = level; अंग्रेजी = english; "
          "धूम्रपान = smoke; डिग्री योग्यता शिक्षा = degree qualification education; विश्वविद्यालय = university; संदर्भ = reference; आपातकालीन = emergency; प्रबंधक = manager; स्थानांतरित = relocate; तैयार = willing ready; उपयोग इस्तेमाल = use used using; लोगों = people; फोन मोबाइल = phone mobile; नंबर = number; नाम = name",
    "hi-Latn": "apna apni apne khud = own; koi = any; gap = gap gaps; chhod chod chhodna chodna = leaving leave; rahe rahi raha = are leaving; utha uthana = lift; doosra dusra doosri dusri = other another second; gaadi gadi = vehicle car; matrubhasha = native mother tongue; logo logon log = people; manage = manage; ghar = home house; internet connection = internet connection; theek thik sahi = stable reliable good well; chalta chalti = run work stable reliable; serve = serve notice; padega padegi = must need have required; naukri kaam = job work; shehar sheher city = city; rehte rahte = live; shift = shift shifts; "
               "raat night = night; taiyaar tayyar ready = willing ready; kul total = total overall; umar = age old; exp = experience; team = team; travel = travel; relocate shift = relocate move; shuru join = start join joining; degree padhai = degree education; use istemal = use used; js = js javascript; naam = name; number = number; reference = reference; manager = manager; tankhwah = salary; level = level; angrezi = english; cigarette = smoke",
    # Without spaces between the words these are looked for as pieces of the text.
    "ja": "使用経験 = experience using use used; 実務経験 = experience work practical professional; 経験年数 = years experience; 経験 = experience; 何年 = years year; 年数 = years; 使用 = use using used; 実務 = work practical; 現在 = current currently present now; お住まい 居住 = residence live living reside; 都市 = city; 国 = country; 認定資格 資格 = certification certificate qualification; "
          "入社可能日 = start date joining possible available; 入社 = start joining join; 歳以上 = old older 18; 転勤 = transfer relocate relocation move; 英語 = english; レベル = level proficiency; 選択 = select choose; 年収 = annual salary; 希望 = desired expected preferred; 給与 = salary; 最短 = earliest; 開始日 入社日 = start date; 可能 = possible can able; 学歴 = education; 卒業 = graduation graduate graduated; 大学 = university; 言語 = language; 名前 氏名 = name; 電話番号 = phone number; 住所 = address; 通知期間 = notice period",
    "zh": "居住国 = country residence; 居住 = residence live living reside; 现居 = current live living; 城市 = city; 国家 = country; 目前 现在 当前 = current currently now; 工作经验 = experience work; 经验 = experience; 多少年 几年 = years; 年 = year years; 姓名 = name; 电话 手机 = phone mobile; 号码 = number; 地址 = address; 期望 = expected desired; 薪资 工资 = salary; "
          "学历 = education degree; 毕业 = graduation graduate graduated; 大学 = university; 通知期 = notice; 入职 = start joining join; 日期 = date; 使用 = use using used",
}
SMALL = {  # words that carry no meaning of their own here, beyond FUNCTION_WORDS
    "de": "um wurden wurdest in noch ab an uber auf infrage kommen kommt ihnen einem einer eines diese dieser dieses fur pro per dass unserem unserer unseren meine meinen hat hatten sowie insgesamt etwa",
    "fr": "quels quelles par cette ces mon ma mes c j l d s qu y",
    "es": "que quien cuanto cuanta cuantas cual cuales lo le les desde",
    "pt": "que quem quanto quanta quantas quais lhe pelo pela",
    "it": "che chi quanto quanta quante quali nella nello alla allo a/a a/o",
    "nl": "die dat uit per hoeveel welk wie",
    "pl": "prosze swoje ktore jaka jaki ktorym ktorej ktory jakim jakiej tej tym twoj twoim swoje swoj",
    "hi": "कर सकते सकती सकता अपने अपना अपनी करें करने की के को का में से सबसे साथ है हैं आप आपका आपकी आपके क्या कितने कितना कितनी कौन कौनसा या और पर लिए",
    "hi-Latn": "karte karta karti par pe sakta kaun kaunsi wala wale aapne tumhara",
}
