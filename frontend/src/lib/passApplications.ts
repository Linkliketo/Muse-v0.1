import type { PassApplicationIdentityType, PassApplicationStatus, PassGrantStatus } from './api/types';
import type { TranslationKey } from './i18n/translations';

export function applicationStatusClass(status: PassApplicationStatus): string {
  if (status === 'approved') return 'chip-tint-cyan';
  if (status === 'rejected') return 'chip-reject';
  return 'chip-tint-yellow';
}

export function applicationStatusKey(status: PassApplicationStatus): TranslationKey {
  if (status === 'approved') return 'apply.statusApproved';
  if (status === 'rejected') return 'apply.statusRejected';
  return 'apply.statusPending';
}

export function identityTypeKey(identity: PassApplicationIdentityType): TranslationKey {
  switch (identity) {
    case 'student':
      return 'apply.identityStudent';
    case 'teacher':
      return 'apply.identityTeacher';
    case 'researcher':
      return 'apply.identityResearcher';
    default:
      return 'apply.identityOther';
  }
}

export function grantStatusClass(status: PassGrantStatus): string {
  if (status === 'claimed') return 'chip-tint-cyan';
  if (status === 'unclaimed') return 'chip-tint-blue';
  return 'chip-reject';
}

export function grantStatusKey(status: PassGrantStatus): TranslationKey {
  switch (status) {
    case 'claimed':
      return 'account.grantedClaimed';
    case 'expired':
      return 'account.grantedExpired';
    case 'revoked':
      return 'account.grantedRevoked';
    default:
      return 'account.grantedUnclaimed';
  }
}
