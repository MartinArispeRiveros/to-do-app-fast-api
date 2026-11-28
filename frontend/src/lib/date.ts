import { format } from 'date-fns';

const ISO_DATE_PREFIX = /^(\d{4})-(\d{2})-(\d{2})/;

/**
 * Extracts a YYYY-MM-DD value for <input type="date"> without timezone shifts.
 */
export function extractDateInputValue(dueDate?: string | null): string {
  if (!dueDate) return '';

  const match = ISO_DATE_PREFIX.exec(dueDate.trim());
  if (match) {
    return `${match[1]}-${match[2]}-${match[3]}`;
  }

  const parsed = new Date(dueDate);
  if (Number.isNaN(parsed.getTime())) {
    return '';
  }

  return format(parsed, 'yyyy-MM-dd');
}

/**
 * Formats a calendar due date consistently across all timezones (UTC- and UTC+)
 * without shifting days due to UTC vs. local midnight conversion.
 */
export function formatDueDate(dueDate?: string | null): string | null {
  if (!dueDate) return null;

  const match = ISO_DATE_PREFIX.exec(dueDate.trim());
  if (match) {
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    const localCalendarDate = new Date(year, month - 1, day);
    if (
      localCalendarDate.getFullYear() === year &&
      localCalendarDate.getMonth() === month - 1 &&
      localCalendarDate.getDate() === day
    ) {
      return format(localCalendarDate, 'MMM dd, yyyy');
    }
    return null;
  }

  const parsed = new Date(dueDate);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }

  return format(parsed, 'MMM dd, yyyy');
}
