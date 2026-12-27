import type {Reading} from './company';
export type OfficeSession = {
  updateCompany(snapshot: Reading): void;
  dispose(): void;
};
export function mountOffice(view: Window, company: boolean): OfficeSession;
