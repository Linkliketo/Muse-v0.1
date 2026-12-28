import { describe, expect, it } from 'vitest';
import { CONTACTS, FOOTER_CONTACTS } from './constants/contacts';

describe('footer contact links', () => {
  it('exposes the exact email, phone and GitHub channels', () => {
    expect(CONTACTS.email).toBe('link@cug.edu.cn');
    expect(CONTACTS.phone).toBe('17857509001');
    expect(CONTACTS.github).toBe('https://github.com/Linkliketo/Muse-v0.1');
    expect(FOOTER_CONTACTS).toEqual([
      { id: 'email', href: 'mailto:link@cug.edu.cn', label: 'link@cug.edu.cn' },
      { id: 'phone', href: 'tel:17857509001', label: '17857509001' },
      { id: 'github', href: 'https://github.com/Linkliketo/Muse-v0.1', label: 'https://github.com/Linkliketo/Muse-v0.1' },
    ]);
  });
});
