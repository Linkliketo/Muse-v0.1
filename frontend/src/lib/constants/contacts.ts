/** Public research-group contact channels shown in the site-wide footer. */
export const CONTACTS = {
  email: 'link@cug.edu.cn',
  phone: '17857509001',
  github: 'https://github.com/Linkliketo/Muse-v0.1',
} as const;

export interface FooterContactLink {
  id: 'email' | 'phone' | 'github';
  href: string;
  label: string;
}

export const FOOTER_CONTACTS: FooterContactLink[] = [
  { id: 'email', href: `mailto:${CONTACTS.email}`, label: CONTACTS.email },
  { id: 'phone', href: `tel:${CONTACTS.phone}`, label: CONTACTS.phone },
  { id: 'github', href: CONTACTS.github, label: CONTACTS.github },
];
