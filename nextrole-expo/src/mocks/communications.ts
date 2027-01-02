import type {
  HrContact,
  NaukriAlertSettings,
  NotificationStatus,
  RecruiterReply,
  WhatsAppStatus,
} from '@/types';

const now = Date.now();
const minsAgo = (m: number) => new Date(now - m * 60_000).toISOString();
const hoursAgo = (h: number) => new Date(now - h * 3_600_000).toISOString();
const daysAgo = (d: number) => new Date(now - d * 86_400_000).toISOString();

export const MOCK_RECRUITER_REPLIES: RecruiterReply[] = [
  {
    id: 501,
    from_name: 'Neha Deshmukh',
    from_email: 'neha.d@northwind-cloud.example',
    company: 'Northwind Cloud India',
    job_id: 4102,
    job_title: 'Staff Platform Engineer',
    subject: 'Re: Staff Platform Engineer — Quick intro call',
    received_at: minsAgo(36),
    snippet: 'Would Thursday afternoon between 3–5 PM IST work for a 30-minute technical screen?',
    incoming_body:
      'Hi Asha,\n\nThanks for reaching out about our Staff Platform Engineer role in Bengaluru. Our platform lead reviewed your Kubernetes migration notes and would love to chat.\n\nWould Thursday afternoon between 3–5 PM IST work for a 30-minute technical screen?\n\nBest,\nNeha Deshmukh',
    draft:
      'Hi Neha,\n\nThursday at 3:30 PM IST works well for me. I have attached my latest resume for reference and look forward to speaking with the platform lead.\n\nBest,\nAsha Kulkarni',
    attach_resume: true,
    status: 'pending_review',
  },
  {
    id: 502,
    from_name: 'Marcus Reed',
    from_email: 'm.reed@quillmark-data.example',
    company: 'Quillmark Data',
    job_id: 4111,
    job_title: 'Cloud Infrastructure Architect',
    subject: 'Quillmark Data — Contractor band confirmation',
    received_at: hoursAgo(4),
    snippet: 'Confirming this role supports remote India EOR within $135k–$165k USD annually.',
    incoming_body:
      'Hello Asha,\n\nQuick check before we schedule interviews: we hire in India through an EOR partner within $135k–$165k USD/year. Does that match your expectations, and can you overlap 4 hours with US East?',
    draft:
      'Hi Marcus,\n\nYes, $135k–$165k USD/year through EOR matches my target, and I can comfortably cover 4 hours of US East overlap (up to 10:30 PM IST). Happy to share two slots this week.\n\nThanks,\nAsha',
    attach_resume: false,
    status: 'pending_review',
  },
  {
    id: 503,
    from_name: 'Priya Menon',
    from_email: 'priya@deccangrid.example',
    company: 'Deccan Grid Labs',
    job_id: 4123,
    job_title: 'Senior Cloud Security & Platform Eng',
    subject: 'Application confirmed — next steps',
    received_at: daysAgo(1),
    snippet: 'Your resume is with the hiring manager; expect an update by Monday.',
    incoming_body:
      'Hi Asha,\n\nYour application #DG-8841 is confirmed and with our security infrastructure hiring manager. We will share scheduling details by Monday.',
    draft: 'Thanks Priya, appreciate the update. Looking forward to Monday.',
    attach_resume: false,
    status: 'sent',
  },
  {
    id: 504,
    from_name: 'Rohan Kapoor',
    from_email: 'r.kapoor@solstice-fin.example',
    company: 'Solstice FinTech',
    job_id: 4116,
    job_title: 'Senior Release & Reliability Engineer',
    subject: 'Follow-up on release engineering pipeline role',
    received_at: hoursAgo(10),
    snippet: 'Previous send timed out — check Gmail Sent folder before replying again.',
    incoming_body:
      'Hi Asha,\n\nSaw your note on canary delivery pipelines. Could you share your notice period buyout flexibility?',
    draft: 'Hi Rohan, my official notice is 30 days and negotiable to 15 days for the right role.',
    attach_resume: false,
    status: 'send_uncertain',
  },
  {
    id: 505,
    from_name: 'Automated Digest',
    from_email: 'noreply@jobdigest.example',
    company: 'JobDigest',
    subject: 'Weekly DevOps hiring roundup',
    received_at: daysAgo(3),
    snippet: 'Generic marketing digest — ignored.',
    incoming_body: 'This is a generic newsletter digest.',
    draft: '',
    attach_resume: false,
    status: 'ignored',
  },
];

export const MOCK_HR_CONTACTS: HrContact[] = [
  {
    id: 801,
    name: 'Neha Deshmukh',
    email: 'neha.d@northwind-cloud.example',
    company: 'Northwind Cloud India',
    role: 'Staff Technical Recruiter',
    city: 'Bengaluru',
    confidence: 'high',
    status: 'replied',
    source_url: 'https://northwind-cloud.example/team/careers',
    last_contacted_at: hoursAgo(12),
  },
  {
    id: 802,
    name: 'Kavita Nair',
    email: 'kavita.nair@harborlight.example',
    company: 'Harborlight Health',
    role: 'Talent Partner, Engineering',
    city: 'Remote',
    confidence: 'high',
    status: 'verified',
    source_url: 'https://harborlight.example/jobs/devops',
  },
  {
    id: 803,
    name: 'Arjun Shetty',
    email: 'arjun.s@banyan-infra.example',
    company: 'Banyan Infra',
    role: 'Engineering Recruiting Lead',
    city: 'Hyderabad',
    confidence: 'medium',
    status: 'emailed',
    source_url: 'https://banyan-infra.example/careers',
    last_contacted_at: daysAgo(2),
  },
  {
    id: 804,
    name: 'Hiring Desk',
    email: 'talent@kestrel-sys.example',
    company: 'Kestrel Systems',
    role: 'Recruiting Alias',
    city: 'Pune',
    confidence: 'high',
    status: 'new',
    source_url: 'https://kestrel-sys.example/careers/sre',
  },
  {
    id: 805,
    name: 'Legacy Talent Alias',
    email: 'old-jobs@example-bounce.example',
    company: 'Bluepine Analytics',
    role: 'Generic inbox',
    city: 'Noida',
    confidence: 'low',
    status: 'bounced',
    source_url: 'https://bluepine.example/contact',
  },
];

export const MOCK_WHATSAPP_STATUS: WhatsAppStatus = {
  gateway_online: true,
  linked: true,
  webhook_active: true,
  account_label: '+91 98450 ••142',
  pairing_code: 'K7M2-9P4Q',
  pairing_expires_at: new Date(now + 4 * 60_000).toISOString(),
  qr_hint: 'Use 8-character code or scan QR inside WhatsApp Linked Devices.',
  sent_today: 2,
  replied_count: 1,
  contacts_total: 4,
  settings: {
    template: 'Hi {name}, I am {candidate} — sharing my profile for the {role} role at {company}. Happy to send details if relevant.',
    daily_cap: 10,
    delay_sec: 45,
    default_country_code: '+91',
    recipients_expect_my_message: false,
  },
  contacts: [
    {
      id: 901,
      name: 'Neha Deshmukh',
      phone: '+91 98450 00911',
      company: 'Northwind Cloud India',
      role: 'Staff Platform Engineer',
      status: 'replied',
      last_message_at: hoursAgo(6),
      last_reply: 'Thanks Asha, sent an email invite!',
    },
    {
      id: 902,
      name: 'Kavita Nair',
      phone: '+91 98200 00418',
      company: 'Harborlight Health',
      role: 'Senior DevOps Engineer',
      status: 'new',
    },
    {
      id: 903,
      name: 'Arjun Shetty',
      phone: '+91 99000 00231',
      company: 'Banyan Infra',
      role: 'Kubernetes Platform Lead',
      status: 'sent',
      last_message_at: daysAgo(1),
    },
    {
      id: 904,
      name: 'Samir Rao',
      phone: '+91 98111 00774',
      company: 'Saffron Commerce',
      role: 'Principal Cloud Engineer',
      status: 'optout',
      last_message_at: daysAgo(4),
    },
  ],
};

export const MOCK_NAUKRI_ALERTS: NaukriAlertSettings = {
  enabled: true,
  last_synced_at: minsAgo(42),
  last_imported_count: 6,
  unread_alerts: 3,
};

export const MOCK_NOTIFICATION_STATUS: NotificationStatus = {
  ntfy: {
    configured: true,
    server: 'https://ntfy.sh',
    topic_hint: 'nr-asha-•••8f2a',
  },
  telegram: {
    configured: true,
  },
  fcm: {
    configured: true,
    devices: 1,
  },
  last_test: {
    at: hoursAgo(5),
    sent: true,
    message: 'Delivered to FCM and ntfy.',
  },
};
