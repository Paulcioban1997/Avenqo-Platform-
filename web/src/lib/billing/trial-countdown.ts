export function formatTrialCountdown(
  endsAt: string | null | undefined,
  now: number,
  locale: string,
): string | null {
  if (!endsAt) return null;

  const endTime = new Date(endsAt).getTime();
  if (!Number.isFinite(endTime)) return null;

  const remainingSeconds = Math.max(0, Math.ceil((endTime - now) / 1000));
  const days = Math.floor(remainingSeconds / 86_400);
  const hours = Math.floor((remainingSeconds % 86_400) / 3_600);
  const minutes = Math.floor((remainingSeconds % 3_600) / 60);
  const seconds = remainingSeconds % 60;
  const formatDays = new Intl.NumberFormat(locale, { useGrouping: false });
  const formatTime = new Intl.NumberFormat(locale, {
    minimumIntegerDigits: 2,
    useGrouping: false,
  });

  return `${formatDays.format(days)}d ${formatTime.format(hours)}h ${formatTime.format(minutes)}m ${formatTime.format(seconds)}s`;
}
