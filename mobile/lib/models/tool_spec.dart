/// One hub tool as described by GET /api/v1/tools (same catalogue the MCP server publishes).
class ToolSpec {
  ToolSpec({
    required this.name,
    required this.description,
    required this.properties,
    required this.required,
    required this.readOnly,
    required this.destructive,
  });

  final String name;
  final String description;
  final Map<String, Map<String, dynamic>> properties;
  final List<String> required;
  final bool readOnly;
  final bool destructive;

  factory ToolSpec.fromJson(Map<String, dynamic> j) {
    final schema =
        (j['inputSchema'] as Map?)?.cast<String, dynamic>() ?? const {};
    final props = <String, Map<String, dynamic>>{};
    ((schema['properties'] as Map?) ?? const {}).forEach(
      (k, v) => props[k as String] = (v as Map).cast<String, dynamic>(),
    );
    final ann = (j['annotations'] as Map?)?.cast<String, dynamic>() ?? const {};
    return ToolSpec(
      name: j['name'] as String,
      description: (j['description'] as String?) ?? '',
      properties: props,
      required: ((schema['required'] as List?) ?? const []).cast<String>(),
      readOnly: ann['readOnlyHint'] == true,
      destructive: ann['destructiveHint'] == true,
    );
  }

  /// The form [ToolSpec.fromJson] reads.
  Map<String, dynamic> toJson() => {
    'name': name,
    'description': description,
    'inputSchema': {'properties': properties, 'required': required},
    'annotations': {'readOnlyHint': readOnly, 'destructiveHint': destructive},
  };

  /// Plain title, e.g. "send_hr_emails" -> "Send HR emails". Unknown tools
  /// fall back to the capitalised name.
  String get title => toolTitle(name);

  /// Plain-language description for the owner; the server's technical text
  /// is used only for tools without one.
  String get plainDescription => _plainDescriptions[name] ?? description;

  String get category => toolCategory(name);
}

const _titles = <String, String>{
  'apply_jobs': 'Apply to jobs',
  'autopilot_run': 'Start applying',
  'find_hr_emails': 'Find HR emails',
  'send_hr_emails': 'Send HR emails',
  'career_scan': 'Company career search',
  'career_apply': 'Company career applications',
  'scan_hiring_posts': 'Hiring posts',
  'find_company_emails': 'Find emails at a company',
  'verify_email': 'Check an email address',
  'compose_email': 'Write an application email',
  'send_email': 'Send one email',
  'sync_resume': 'Update resume on Naukri',
  'login_platform': 'Link accounts',
  'tracker_report': 'Reports',
  'hub_status': 'Server status',
};

const _plainDescriptions = <String, String>{
  'apply_jobs': 'Search and apply on the job boards you pick, using your profile and saved sign-in. Practice mode is on by default, so nothing is submitted until you turn it off and confirm.',
  'autopilot_run': 'Search, match, apply and prepare recruiter emails in one run. Practice mode is on by default.',
  'find_hr_emails': 'Find recruiter and HR email addresses at companies in a country, state or city. Enter at least one location. Leave industry empty to search all industries.',
  'send_hr_emails': 'Email your best-matched HR contacts from your Gmail with your resume attached. Practice mode is on by default. Daily caps and one email per company are always enforced.',
  'career_scan': 'Find open roles directly on company career pages.',
  'career_apply': 'Fill in application forms on company career pages. Practice mode is on by default.',
  'scan_hiring_posts':
      'Find LinkedIn posts from people who are hiring for your roles.',
  'find_company_emails': 'Find recruiter contacts at one company.',
  'verify_email': 'Check whether an email address can receive mail.',
  'compose_email': 'Draft a tailored application email for one job.',
  'send_email': 'Send one custom email. Practice mode is on by default.',
  'sync_resume': 'Upload your saved resume to your Naukri profile.',
};

String toolTitle(String name) {
  final known = _titles[name];
  if (known != null) return known;
  final s = name.replaceAll('_', ' ');
  return s.isEmpty ? s : s[0].toUpperCase() + s.substring(1);
}

const _categories = <String, List<String>>{
  'Discover jobs': [
    'search_jobs',
    'multi_board_search',
    'job_detail',
    'list_jobs',
    'scan_hiring_posts',
    'hiring_post_queries',
    'career_scan',
  ],
  'Apply': [
    'apply_jobs',
    'login_platform',
    'prepare_linkedin',
    'tailor_application',
    'verify_resume_pdf',
    'guard_job_posting',
  ],
  'Autopilot': ['autopilot_run', 'autopilot_stop', 'run_status', 'cancel_run'],
  'Find contacts': [
    'find_contact',
    'find_hr_emails',
    'find_company_emails',
    'lead_finder_search',
    'mailscout_find_emails',
    'verdict_email_tool',
    'verify_email',
    'add_hr_contact',
    'list_hr_contacts',
    'suppress_contact',
  ],
  'Outreach': [
    'compose_email',
    'send_email',
    'send_hr_emails',
    'generate_linkedin_pitch',
  ],
  'Status': ['hub_status', 'tracker_report'],
};

String toolCategory(String name) {
  for (final e in _categories.entries) {
    if (e.value.contains(name)) return e.key;
  }
  return 'Other';
}

const categoryOrder = [
  'Status',
  'Discover jobs',
  'Apply',
  'Autopilot',
  'Find contacts',
  'Outreach',
  'Other',
];
