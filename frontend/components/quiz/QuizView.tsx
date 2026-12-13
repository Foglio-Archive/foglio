"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/Button";
import { getQuizGenres } from "@/lib/api/quiz";
import type { Genre } from "@/lib/api/catalog";
import { useQuiz } from "./useQuiz";
import { useQuizNavigation } from "./useQuizNavigation";
import styles from "./Quiz.module.css";

// 채점 결과 목록에 보이는 문제 분류 이름. Game 계약의 category 값(영문)을 화면 문구로 바꾼다.
const CATEGORY_LABELS: Record<string, string> = { director: "감독", actor: "출연 배우", genre: "장르", title: "영화 제목", release_year: "개봉 연도" };

// 시작부터 결과까지 상태를 유지하고 별도 패널 개폐로 게임을 초기화하지 않는다.
// 장르 선택 상태에 함께 담는 "내가 본 영화" 모드 값(장르 ID와 겹치지 않는 문자열).
const WATCHED = "watched";

export function QuizView() {
  const params = useSearchParams();
  const mock = params.get("quiz_mock") === "1";
  const mockState = mock ? params.get("quiz_mock_state") ?? undefined : undefined;
  const source = useMemo(() => ({ mock, state: mockState }), [mock, mockState]);
  const quiz = useQuiz(source);
  const [genreId, setGenreId] = useState("");
  const [genres, setGenres] = useState<Genre[]>([]);
  const [genreStatus, setGenreStatus] = useState<"loading" | "ready" | "error">("loading");
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [leaveError, setLeaveError] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const feedbackRegion = useRef<HTMLDivElement>(null);
  const question = quiz.session?.questions.find((item) => item.number === quiz.number);
  const generating = quiz.busy === "create";
  const blocked = !!quiz.busy || !!quiz.failure?.restart;
  useQuizNavigation(quiz.active, quiz.discard, setLeaveError);

  useEffect(() => {
    let live = true;
    getQuizGenres(source).then((items) => { if (live) { setGenres(items); setGenreStatus("ready"); } }, () => { if (live) setGenreStatus("error"); });
    return () => { live = false; };
  }, [source, catalogAttempt]);
  // 문항 전환과 피드백 표시 뒤 키보드 읽기 시작점을 이동한다.
  useEffect(() => { if (quiz.session || quiz.result) heading.current?.focus(); }, [quiz.number, quiz.session, quiz.result]);
  useEffect(() => { if (quiz.feedback) feedbackRegion.current?.focus(); }, [quiz.feedback]);

  const failure = quiz.failure;
  return <section className={styles.quiz} aria-label="영화 퀴즈">
    <header className={styles.intro}>
      <h1>{quiz.result ? "QUIZ RESULT." : "THE MOVIE QUIZ."}</h1>
      <p>{quiz.result ? "오늘의 영화 퀴즈 결과" : question ? `문제 ${quiz.number} / ${quiz.session!.questions.length}` : "영화에 대한 당신의 기억을 시험해 보세요."}</p>
    </header>
    {question && !quiz.result && <div className={styles.progress} role="progressbar" aria-label="현재 문제" aria-valuemin={0} aria-valuemax={5} aria-valuenow={quiz.number}><span style={{ width: `${quiz.number / 5 * 100}%` }} /></div>}
    <div className={`${styles.card} ${quiz.result ? styles.result : ""}`} aria-busy={!!quiz.busy}>
      {!quiz.session && !generating && <>
        <h2 ref={heading} tabIndex={-1} className={styles.startTitle}>오늘의 영화 퀴즈</h2>
        <p className={styles.description}>5문제 / 4지선다 / AI 생성</p>
        {quiz.interrupted && <p className={styles.notice}>이전 게임이 중단되었어요. 진행 내용은 저장되지 않으니 새 게임을 시작해 주세요.</p>}
        <div className={styles.setup}>
          <button type="button" aria-pressed={!genreId} className={`${styles.mode} ${!genreId ? styles.chosen : ""}`} onClick={() => setGenreId("")}>전체 영화 퀴즈</button>
          <button type="button" aria-pressed={genreId === WATCHED} className={`${styles.mode} ${genreId === WATCHED ? styles.chosen : ""}`} onClick={() => setGenreId(WATCHED)}>내가 본 영화 퀴즈</button>
          <label className={styles.srOnly} htmlFor="quiz-genre">퀴즈 장르 선택</label>
          <select id="quiz-genre" className={`${styles.genre} ${genreId && genreId !== WATCHED ? styles.genreChosen : ""}`} value={genreId === WATCHED ? "" : genreId} disabled={genreStatus !== "ready"} onChange={(event) => setGenreId(event.target.value)}>
            <option value="">{genreStatus === "loading" ? "장르 불러오는 중..." : genreStatus === "error" ? "장르를 불러오지 못했어요" : "장르 선택"}</option>
            {genres.map((genre) => <option key={genre.id} value={genre.id}>{genre.name}</option>)}
          </select>
          {genreStatus === "error" && <div className={styles.catalogError}><span role="status">전체 영화 퀴즈는 시작할 수 있어요.</span><Button variant="ghost" onClick={() => { setGenreStatus("loading"); setCatalogAttempt((value) => value + 1); }}>장르 다시 불러오기</Button></div>}
        </div>
      </>}
      {generating && <div className={styles.loading} role="status"><span className={styles.loader} aria-hidden="true" /><h2>영화 퀴즈를 만들고 있어요</h2><p>5개의 문제와 보기를 준비하고 있어요.<br />문제 생성에 시간이 걸릴 수 있어요. 잠시만 기다려 주세요.</p></div>}
      {question && !quiz.result && !generating && <>
        <h2 id="quiz-question" ref={heading} tabIndex={-1} className={styles.question}>{question.text}</h2>
        <fieldset className={styles.choices} disabled={blocked || !!quiz.feedback} aria-labelledby="quiz-question">
          <legend className={styles.srOnly}>정답 선택</legend>
          {question.options.map((option, index) => {
            const checked = quiz.selected === option.id;
            const correct = quiz.feedback?.correct_option_id === option.id;
            return <label key={option.id} className={`${styles.choice} ${checked ? styles.chosen : ""} ${correct ? styles.correct : ""}`}>
              <input type="radio" name="quiz-answer" value={option.id} checked={checked} onChange={() => quiz.setSelected(option.id)} />
              <span>{String.fromCharCode(65 + index)}. {option.text}</span>
              {quiz.feedback && (correct || checked) && <strong className={styles.answerLabel}>{correct ? "정답" : "내 선택"}</strong>}
            </label>;
          })}
        </fieldset>
        {quiz.feedback && <div ref={feedbackRegion} className={styles.feedback} tabIndex={-1} role="status"><strong>{quiz.feedback.is_correct ? "정답이에요!" : "아쉬워요. 정답을 확인해 보세요."}</strong><p>{quiz.feedback.explanation}</p></div>}
      </>}
      {quiz.result && <>
        <h2 ref={heading} tabIndex={-1} className={styles.score} aria-label={`${quiz.result.total}문제 중 ${quiz.result.score}문제 정답`}>{quiz.result.score} / {quiz.result.total}</h2>
        <p className={styles.title}>{quiz.result.title}</p>
        <div className={styles.reviews} aria-label="문제별 해설">{quiz.result.review.map((item, index) => {
          const right = item.selected_option_id === item.correct_option_id;
          return <details key={item.question.id} className={styles.review}>
            <summary><span className={styles.reviewTitle}><span className={styles.reviewIndex}>{index + 1}</span>{CATEGORY_LABELS[item.question.category] ?? "영화 퀴즈"}</span><span className={`${styles.reviewStatus} ${right ? styles.right : styles.incorrect}`}>{right ? "✓ 정답" : "✕ 오답"}</span></summary>
            <div className={styles.explanation}>
              <h3>{item.question.text}</h3>
              <ul className={styles.reviewOptions} aria-label="보기">
                {item.question.options.map((option, optionIndex) => {
                  const isCorrect = option.id === item.correct_option_id;
                  const isMine = option.id === item.selected_option_id;
                  return <li key={option.id} className={`${styles.reviewOption} ${isCorrect ? styles.reviewCorrect : isMine ? styles.reviewWrong : ""}`}>
                    <span>{String.fromCharCode(65 + optionIndex)}. {option.text}</span>
                    {(isCorrect || isMine) && <span className={styles.reviewTags}>{isCorrect && <strong className={styles.tagCorrect}>정답</strong>}{isMine && <strong className={styles.tagMine}>내 선택</strong>}</span>}
                  </li>;
                })}
              </ul>
              <div className={styles.explanationBox}><strong>해설</strong><p>{item.explanation}</p></div>
            </div>
          </details>;
        })}</div>
        <p className={styles.reviewHint}>문제를 누르면 정답과 해설을 볼 수 있어요.</p>
      </>}
      {(failure || leaveError) && <div className={styles.error} role="alert"><p>{failure?.message ?? leaveError}</p>{!!quiz.remaining && <p>{quiz.remaining}초 후 다시 시도할 수 있어요.</p>}
        {failure?.restart && <Button variant="secondary" disabled={!!quiz.busy} onClick={() => void quiz.reset()}>새 게임 준비</Button>}
        {failure && !failure.restart && <Button variant="secondary" disabled={!!quiz.busy || quiz.remaining > 0} onClick={() => void quiz.retry()}>다시 시도</Button>}
      </div>}
      {!generating && <footer className={styles.actions}>
        {quiz.result ? <Button className={styles.primary} disabled={!!quiz.busy} onClick={() => void quiz.reset()}>{quiz.busy ? "게임 정리 중..." : "다시 하기"}</Button>
          : !quiz.session ? <Button className={styles.primary} disabled={!!quiz.busy || quiz.remaining > 0} onClick={() => void (genreId === WATCHED ? quiz.start("watched") : quiz.start(genreId ? "genre" : "all", genreId ? Number(genreId) : undefined))}>게임 시작</Button>
          : quiz.feedback ? <Button className={styles.primary} disabled={blocked} onClick={() => void quiz.advance()}>{quiz.busy ? "결과 불러오는 중..." : quiz.feedback.completed ? "결과 보기" : "다음 문제"}</Button>
          : <Button className={styles.primary} disabled={blocked || !quiz.selected} onClick={() => void quiz.submit()}>{quiz.busy ? "채점 중..." : "정답 제출"}</Button>}
      </footer>}
    </div>
  </section>;
}
