import type { SessionTimeline } from '@/domain/types';
import { formatTime } from '@/ui/lib/format';
import s from './MySessionsPage.module.css';

export function SessionTimelineList({ timeline }: { timeline: SessionTimeline }) {
  if (!timeline.events.length) return null;
  return (
    <div className={s.timelineWrap}>
      <p className={s.meta}>
        {timeline.subjectName} · Tutor: {timeline.tutorLabel} · Horario: {timeline.scheduledLabel}
      </p>
      <ol className={s.timeline} aria-label="Qué pasó con esta tutoría">
        {timeline.events.map((e) => (
          <li key={`${e.at}-${e.kind}-${e.text}`} className={s.timelineEvent} data-kind={e.kind}>
            <time className={s.timelineWhen} dateTime={e.at}>
              {formatTime(e.at)}
            </time>
            <p className={s.timelineText}>{e.text}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}