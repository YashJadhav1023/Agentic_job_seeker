## Identity and links
Full name: Rohan Tiwarekar
Middle name: S
Email: rohan.tiwarekar@example.org
Phone: +1 512 555 0142
Current city: Austin
State: Texas
Country: United States
Postal code: 78701
Nationality: Indian
LinkedIn: https://www.linkedin.com/in/rohan-tiwarekar-example
GitHub: https://github.com/rohan-tiwarekar-example
Portfolio: https://rohan-tiwarekar.example.org

## Current work
Current role: Senior Platform Engineer
Current company: Palmetto Grid Software
Total experience: 9 years

## Skill years
AWS: 6 years
Terraform: 5 years
Kubernetes: 4 years
Python: 8 years
Go: 3 years
PostgreSQL: 7 years
Kafka: 18 months
Java: 2 years
Skills: Docker, Linux, Helm, Prometheus, Grafana, GitHub Actions, Jenkins, Redis, gRPC, Ansible

## Education
Highest qualification: Master's degree
Degree: Master of Science in Computer Science
Branch: Computer Science
University: Lakeview Example State University
Graduation year: 2017
CGPA: 3.7

## Notice and availability
Notice period: 14 days
Notice negotiable: No
Serving notice: No
Can join immediately: No

## Location and work mode
Preferred locations: Austin, Denver
Work mode: hybrid
Willing to relocate: No
Willing to travel: 15%
Open to shifts: No
Open to night shifts: No

## Work permission
Authorized to work in United States: Yes
Authorized to work in India: Yes
Authorized to work in Canada: No
Needs visa sponsorship in United States: Yes
Needs visa sponsorship in India: No
Needs visa sponsorship in Canada: Yes

## Compensation
Current salary: USD 168000 base per year
Expected salary: USD 185000 base per year
Minimum salary: USD 175000 base per year
Expected salary when a form names no currency: USD 185000 base per year
Reason for change: My team moves to another city next year and I want to stay in Austin

## Personal facts for forms
At least 18 years old: Yes
Valid passport: Yes
Driving licence: Yes
Languages: English - fluent, Hindi - native, Spanish - A2

## Standing answers
Relatives at the employer: No
Worked for the employer before: No
Holding other job offers: Yes
Other paid work or directorships: No
Non-compete or similar agreement: Yes
Background check: Yes
Interviews on working days: Yes
Office days in my preferred locations: Yes
Fixed-term contracts: No

## Work experience
Job 1 employer: Palmetto Grid Software
Job 1 title: Senior Platform Engineer
Job 1 type: full time
Job 1 start: 2021-03
Job 1 end: present
Job 1 city: Austin
Job 1 tasks: I run the Kubernetes clusters that serve 60 internal services. I maintain Terraform modules for 9 AWS accounts. I built the deployment pipeline with GitHub Actions and Helm. I am on call for one week in every five. I mentor 2 junior engineers.
Job 1 tools: AWS, Kubernetes, Terraform, Helm, GitHub Actions, Go, Prometheus, Grafana
Job 1 results: I cut the monthly AWS bill by 22 percent by moving batch jobs to spot instances. A deployment takes 11 minutes now, it took 48 minutes before.
Job 2 employer: Copperleaf Example Payments
Job 2 title: Backend Engineer
Job 2 type: full time
Job 2 start: 2017-08
Job 2 end: 2021-02
Job 2 city: Denver
Job 2 tasks: I wrote payment services in Python with PostgreSQL. I built a refund service in Java. I introduced Kafka for the ledger events. I moved 14 services from virtual machines to Docker containers.
Job 2 tools: Python, PostgreSQL, Java, Kafka, Docker, Jenkins
Job 2 results: The nightly ledger check that needed 5 hours finished in 40 minutes after I changed the queries.
Job 3 employer: Lakeview Example State University
Job 3 title: Teaching Assistant
Job 3 type: part time
Job 3 start: 2015-09
Job 3 end: 2017-05
Job 3 city: Lakeview
Job 3 tasks: I held weekly tutorials on operating systems for 35 students and graded their homework.
Job 3 tools: C, Linux

## Projects
Project 1 name: Drift watcher
Project 1 purpose: It reports when somebody changes an AWS account by hand.
Project 1 my part: I wrote the whole tool in Go and I still maintain it. It is open source.
Project 1 tools: Go, Terraform, AWS
Project 1 link: https://github.com/rohan-tiwarekar-example/drift-watcher
Project 2 name: Ledger replay
Project 2 purpose: It rebuilds the state of the payment ledger from its events after an outage.
Project 2 my part: I designed the replay order and wrote the consumer. A colleague wrote the report page.
Project 2 tools: Kafka, Python, PostgreSQL
Project 3 name: Quiet pager
Project 3 purpose: Engineers on call are woken only by alarms that need a person.
Project 3 my part: I read all alarms of three months, deleted 41 rules that nobody had acted on and wrote a short guide for new rules in Prometheus.
Project 3 tools: Prometheus, Grafana
Project 4 name: One command workspace
Project 4 purpose: A new engineer gets a working development environment on the first day.
Project 4 my part: I wrote the setup in Docker and Python together with one colleague. Setting up a laptop took two days before and takes 45 minutes now.
Project 4 tools: Docker, Python, Linux
Project 5 name: Backup drill
Project 5 purpose: We know that a PostgreSQL backup can really be restored.
Project 5 my part: I wrote the job that restores one backup every week into an empty database and compares the number of rows.
Project 5 tools: PostgreSQL, Python, Kubernetes

## Work in detail
The clusters: We run three production clusters and one for tests. Each internal team has its own namespace with limits for memory and processor time. I plan the upgrades, first on the test cluster, then on the smallest production cluster in the next week. I write the upgrade notes and I tell every team which old settings they must remove. The last four upgrades were done during working hours.

The accounts: Each AWS account is described in Terraform. A change starts as a pull request, a colleague reads the plan and the pipeline applies it. I split one very large module into small ones, because nobody dared to touch it. I also wrote the rule that every resource needs the name of a team, and since then we know who pays for what.

The bill: Our batch jobs ran on normal instances day and night. I looked at their logs and saw that most of them could stop and start again without harm. I moved them to spot instances, one group each week, and kept two jobs on normal instances because they must finish before six in the morning. The bill went down and no report was late.

The payment services: At Copperleaf Example Payments I worked in a team of six engineers. I wrote the service that books a card payment, and later the refund service in Java because the partner bank gave us a Java library. When we introduced Kafka, I wrote the first consumer and the guide for the other teams. I took part in the weekly meeting with the support team and fixed the errors that customers saw most often.

The move to containers: The services ran on virtual machines that had been set up by hand. I wrote one Dockerfile for each service, let the old and the new version run side by side for a week and compared their answers. Two services had secret settings that only one person knew. I moved those settings to a shared place and wrote them down.

On call: I keep a notebook of every night call with the cause and the fix. Once each month we choose the one that cost us the most sleep and remove its cause. The number of night calls is lower than in my first year, but I have no exact number for it.

What I learned from support work: In the weekly meeting at Copperleaf Example Payments I heard the words that customers used. They never said that a service was slow, they said that they had clicked twice. We added a message after the first click and the double payments almost disappeared. I still ask the support team first when I want to know what is really broken.

How I like to work: I write a short plan before a large change and I ask one person to attack it. I prefer small pull requests that a colleague can read in ten minutes. I keep my calendar free in the morning and I put meetings after lunch. When something breaks I write down the times first and the opinions later. I like tools that are boring and well known, and I add a new one only when an old one is removed. A good week for me is a week in which nobody noticed the platform.

## More education and certificates
Education 2 degree: Bachelor of Engineering in Information Technology
Education 2 school: Pune Example College of Engineering
Education 2 year: 2015
Certificate 1 name: Example Cloud Architect Associate
Certificate 1 issuer: Example Cloud Academy
Certificate 1 year: 2023
Certificate 2 name: Example Container Administrator
Certificate 2 issuer: Example Container Foundation
Certificate 2 year: 2022

## Other facts
Note on work permission: I work in the United States on an H-1B visa. A new employer must transfer it.
Note on non-compete: My contract forbids me to work for another power grid software company for 6 months after I leave.
Note on other offers: One company made me an offer and I must answer by the end of January.
Note on on-call: I accept on-call duty for at most one week each month.
Note on office days: I come to the office in Austin on at most 3 days each week.
Note on Azure: I have never used Azure in production. I followed one course.
Note on Google Cloud: I have no experience with Google Cloud.
Note on management: I mentor junior engineers. I have never been a people manager and I have never hired anyone.
Note on Rust: I am learning Rust and I have not used it at work.
Note on clearance: I do not hold a security clearance.
Note on certificates: My container administrator certificate expired in 2025.
Note on talks: I gave one talk at a local meetup in Austin in 2024 about cloud costs.
Note on publications: I have not published any papers.
Note on incident work: I led the response to 3 major outages at Palmetto Grid Software.
Note on time zone: I live in the Central Time zone and I can overlap with teams on the east coast.
Note on equipment: I need a second monitor when I work from home.
Note on compliance: I prepared evidence for one external security audit at Copperleaf Example Payments. I was not the owner of the audit.
Note on budgets: I watch the AWS bill of my team. I do not sign contracts with vendors.
Note on frontend: I can read React code. I have never built a frontend for a customer.
Note on machine learning: I have no experience with machine learning systems.
Note on Windows servers: All servers that I ran were Linux servers.
Note on databases: I tuned PostgreSQL queries and indexes. I have never run Oracle or MongoDB.
Note on serverless: I wrote two small AWS Lambda functions for the billing report.
Note on network: I set up the VPC networks and the VPN for the 9 AWS accounts.
Note on languages at work: I write all documents in English.
Note on relocation: I own a house in Austin and I do not want to move.
Note on remote work: I worked fully remote for 14 months in 2020 and 2021.
Note on interviews: I need two days of notice before an interview.
Note on take home tasks: I accept a take home task of up to 4 hours.
Note on H-1B dates: My present approval ends in September 2028.
Note on green card: My employer has not started a green card process for me.
Note on bonus: My current contract has a yearly bonus of up to 10 percent, it is not in the base salary.
Note on stock: I hold stock options that end when I leave.
Note on volunteering: I repair computers for a public library in Austin on the first Sunday of the month.
Note on gap: I have no gap between my jobs.

## Reusable stories
About me: I am a platform engineer in Austin. For the last years I have run Kubernetes clusters and AWS accounts for a company that writes software for power grids. Before that I wrote payment services in Python. I like systems that a tired person can repair at three in the morning.

Why I want this kind of role: I want to stay in Austin and keep working on the platform that other engineers build on. I enjoy it when a deployment becomes boring.

A hard problem I solved: Our deployments took 48 minutes and engineers avoided them on Fridays. I measured every step of the pipeline and found that the same images were built three times. I built each image once, stored it and let the later steps use it. A deployment takes 11 minutes now and teams deploy on every weekday.

A project: Drift watcher is an open source tool that I wrote in Go. It compares the Terraform state of an AWS account with the real account every hour and reports the differences. I wrote it after a firewall rule that somebody changed by hand caused an outage.

Working in a team: Two teams wanted different rules for the shared Kubernetes cluster. I invited one engineer from each team, we listed the five real conflicts and solved four of them with separate namespaces. For the last one we agreed on a trial of one month.

An outage: I led the response when the message queue of our billing system stopped. I gave one person the task of telling customers, one the task of finding the cause and I restarted the consumers in small groups. The service was back after 70 minutes. Afterwards I wrote the report and we added an alarm for the age of the oldest message.

Mentoring: I mentor two junior engineers. Each of them explains one incident to the team every month, because a person who can explain an outage has understood it.

Learning something new: I had never written Go before I joined Palmetto Grid Software. I rewrote one small Python tool in Go, asked a senior colleague to be strict in the review and got 63 comments. I still have the list. The second tool got nine comments and it runs until today.

Disagreement: A colleague wanted to move all our databases into Kubernetes. I thought that the risk was too high for us. We tried it with one small database for a month and wrote down each problem. In the end we kept the databases outside and both of us could explain why.

## How to answer for me
- Write in the first person, in plain and specific English, without filler or exaggeration.
- Give the exact stored value for a fact. For open questions use a real example from this profile in 2 to 4 sentences.
- Use only employers, tools, dates, numbers and results written in this profile.
- Ask me when a fact is missing or when a form wants my consent.
