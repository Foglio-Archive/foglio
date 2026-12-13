"use client";

import Image, { getImageProps } from "next/image";
import Link from "next/link";
import { useEffect, useId, useRef } from "react";

import { Poster } from "@/components/movie/Poster";
import { findGenre } from "@/lib/design/genres";
import { PROVIDERS, ottLogoSrc } from "@/lib/design/providers";
import type { KinoCategory, KinoRecommendation } from "@/lib/types/kino";
import type { useKinoChat } from "./useKinoChat";
import styles from "./KinoPanel.module.css";

const QUESTIONS = ["오늘 볼 영화 추천해줘", "내 OTT에서 볼 수 있는 영화 추천해줘", "좋아하는 감독의 영화 추천해줘"];
const GROUPS: { category: KinoCategory; title: string }[] = [
  { category: "my_ott", title: "내 OTT에서 만나는 영화" },
  { category: "other_ott", title: "다른 OTT에서 만나는 영화" },
  { category: "general", title: "키노가 추천하는 영화" },
  { category: "elsewhere", title: "OTT 밖에서 만나는 영화" },
];

// 움직이는 WebP는 최적화하지 않고 그대로 쓰고, 움직임 줄이기 설정이면 첫 프레임 정지 이미지로 바꾼다.
function MotionImage({ src, still, alt, width, height, className }: { src: string; still: string; alt: string; width: number; height: number; className?: string }) {
  const { props } = getImageProps({ src, alt, width, height, unoptimized: true });
  return <picture className={className}><source media="(prefers-reduced-motion: reduce)" srcSet={still} /><img {...props} alt={alt} /></picture>;
}

function KinoAvatar({ className }: { className: string }) {
  return <span className={className} aria-hidden="true"><Image src="/kino/kino-avatar.png" alt="" fill sizes="48px" /></span>;
}

// 서버 영화 ID로만 상세 링크를 만들고 기존 포스터와 OTT 자산을 재사용한다.
function Recommendation({ item, onNavigate }: { item: KinoRecommendation; onNavigate: () => void }) {
  const { movie, providers, reason } = item;
  return <Link href={`/movies/${movie.id}`} prefetch={false} onClick={onNavigate} className={styles.card}>
    <Poster title={movie.title} posterUrl={movie.poster_url} posterPath={movie.poster_path} genreIds={movie.genre_ids} sizes="86px" className={styles.poster} />
    <div className={styles.cardBody}>
      <h4>{movie.title}</h4>
      <p className={styles.metadata}>{[movie.release_year, ...movie.genre_ids.map((id) => findGenre(id)?.name).filter(Boolean)].filter(Boolean).join(" / ")}</p>
      <p className={styles.reason}>추천 이유: {reason}</p>
      <div className={styles.providers}>{providers.map((provider) => {
        const known = PROVIDERS.find((entry) => entry.code === provider.code);
        return <span key={provider.provider_id} className={styles.provider}>
          {known && <Image src={ottLogoSrc(known.code)} width={30} height={18} alt="" />}
          {provider.name}
        </span>;
      })}</div>
    </div>
    <svg aria-hidden="true" width="16" height="24" viewBox="0 0 16 24" fill="none"><path d="m5 7 5 5-5 5" stroke="currentColor" strokeWidth="2" /></svg>
  </Link>;
}

// 기존 모달과 같은 native dialog로 ESC, 포커스 제한과 복귀를 처리한다.
export function KinoPanel({ chat }: { chat: ReturnType<typeof useKinoChat> }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const restoreFocus = useRef<HTMLElement | null>(null);
  const follow = useRef(true);
  const titleId = useId();
  const hintId = useId();
  const { open, close, turns, streaming, draft, source } = chat;

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) {
      restoreFocus.current = document.activeElement as HTMLElement | null;
      element.showModal();
      input.current?.focus();
    } else if (!open && element.open) {
      element.close();
      restoreFocus.current?.focus();
    }
  }, [open]);

  useEffect(() => {
    if (open && follow.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [turns, open]);

  // 전송 후에는 끝을 따라가되 사용자가 과거 대화를 읽을 때는 위치를 유지한다.
  function send(value = draft) { follow.current = true; void chat.send(value); }

  return <dialog ref={dialog} id="kino-panel" aria-labelledby={titleId} className={styles.panel}
    onCancel={(event) => { event.preventDefault(); close(); }}
    onClose={() => { if (open) close(); }}
    onClick={(event) => { if (event.target === event.currentTarget) close(); }}>
    <div className={styles.shell}>
      <header className={styles.header}>
        <KinoAvatar className={styles.avatar} />
        <div className={styles.heading}><h2 id={titleId}>키노</h2><p>AI 영화 도우미</p></div>
        <button type="button" className={styles.newChat} onClick={() => { chat.reset(); input.current?.focus(); }}>새 대화</button>
        <button type="button" className={styles.close} aria-label="키노 닫기" onClick={close}><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"><path d="m6 6 12 12M18 6 6 18" stroke="currentColor" strokeWidth="2.5" /></svg></button>
      </header>
      <div ref={scroll} className={styles.scroll} onScroll={() => {
        const element = scroll.current;
        if (element) follow.current = element.scrollHeight - element.scrollTop - element.clientHeight < 72;
      }}>
        {source === "mock" && <p className={styles.mockNotice}>검증용 예시 응답이야. 영화와 OTT 정보는 실제 추천과 다를 수 있어.</p>}
        {!turns.length ? <div className={styles.welcome}>
          <MotionImage src="/kino/kino-wave.webp" still="/kino/kino-wave-still.png" width={320} height={320} alt="손을 흔드는 키노" className={styles.wave} />
          <h3>안녕! 나는 키노야.</h3><p>오늘 어떤 영화가 보고 싶어?</p>
          <h4>이렇게 물어봐도 좋아</h4>
          <div className={styles.questions}>{QUESTIONS.map((question) => <button key={question} type="button" onClick={() => send(question)}>{question}<span aria-hidden="true">&gt;</span></button>)}</div>
        </div> : <div className={styles.conversation}>
          {turns.map((turn, index) => <section key={turn.id} aria-label={`대화 ${index + 1}`} className={styles.turn}>
            <div className={styles.user}><p>{turn.prompt}</p></div>
            {turn.text && <div className={styles.answer}><KinoAvatar className={styles.smallAvatar} /><p data-kino-answer="">{turn.text}</p></div>}
            {turn.items.length > 0 && <div className={styles.recommendations}>{GROUPS.map(({ category, title }) => {
              const items = turn.items.filter((item) => item.category === category);
              return items.length > 0 && <section key={category} aria-label={title} className={styles.group}>
                <h3>{title}</h3>
                {category === "other_ott" && <p className={styles.otherHint}>구독하지 않은 서비스의 추천 영화야.</p>}
                {category === "general" && <p className={styles.otherHint}>구독 서비스를 설정하면 내 OTT에 맞춰 추천받을 수 있어.</p>}
                {category === "elsewhere" && <p className={styles.otherHint}>국내 OTT에서 구독으로 볼 수 없는 작품이야.</p>}
                {items.map((item) => <Recommendation key={item.movie.id} item={item} onNavigate={close} />)}
              </section>;
            })}</div>}
            {turn.status === "streaming" && <div className={styles.generating}>
              {!turn.text && <><h3>네 취향과 구독 중인 OTT를 확인하고 있어요.</h3><p>추천 영화를 찾고 있어. 잠시만 기다려 줘!</p></>}
              {/* 답변 글자가 나오기 시작하면 작게 줄여 글 읽기를 가리지 않는다. */}
              <div className={`${styles.thinking} ${turn.text ? styles.thinkingSmall : ""}`}><MotionImage src="/kino/kino-think.webp" still="/kino/kino-think-still.png" width={320} height={302} alt="" /><span className="sr-only">응답 생성 중</span></div>
            </div>}
            {turn.status === "cancelled" && <p className={styles.incomplete}>응답을 중지했어. 완성되지 않은 답변이야.</p>}
            {turn.status === "error" && <div className={styles.error} role="alert">
              <h3>앗, 답변을 생성하지 못했어.</h3><p>{turn.error?.message}</p>
              {turn.text && <p className={styles.incomplete}>위 답변은 완성되지 않았어.</p>}
              {turn.error?.retryable && index === turns.length - 1 && <button type="button" disabled={streaming} onClick={() => { follow.current = true; void chat.send(turn.prompt, turn.id); }}>다시 시도</button>}
            </div>}
          </section>)}
        </div>}
      </div>
      <p role="status" aria-live="polite" className="sr-only">{streaming ? "키노가 답변을 생성하고 있어." : turns.at(-1)?.status === "done" ? "키노 답변이 완성됐어." : turns.at(-1)?.status === "cancelled" ? "응답을 중지했어." : ""}</p>
      <form className={styles.dock} onSubmit={(event) => { event.preventDefault(); send(); }}>
        <label htmlFor={`${titleId}-message`} className="sr-only">키노 메시지</label>
        <textarea ref={input} id={`${titleId}-message`} value={draft} maxLength={2000} rows={1} placeholder="메시지를 입력하세요" aria-describedby={hintId}
          onChange={(event) => chat.setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) { event.preventDefault(); if (!streaming) send(); }
          }} />
        <button type="submit" disabled={streaming || !draft.trim()}>전송</button>
        {streaming && <button type="button" className={styles.stop} onClick={chat.cancel}>응답 중지</button>}
        <span id={hintId} className="sr-only">최대 2000자. Enter로 전송, Shift+Enter로 줄바꿈.</span>
      </form>
    </div>
  </dialog>;
}
