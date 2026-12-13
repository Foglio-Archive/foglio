// 노션 03 9절의 공개 DTO만 보관해 생성 응답에 정답이 섞이지 않게 한다.
export type QuizMode = "all" | "genre" | "watched";
export type QuizOption = { id: string; text: string };
export type PublicQuestion = { id: string; number: number; category: string; text: string; options: QuizOption[] };
export type QuizSession = { session_id: string; expires_at: string; questions: PublicQuestion[] };
export type QuizAnswer = { question_id: string; selected_option_id: string };
export type AnswerFeedback = QuizAnswer & {
  correct_option_id: string;
  is_correct: boolean;
  explanation: string;
  next_question_number: number | null;
  completed: boolean;
};
export type QuizResult = {
  score: number;
  total: number;
  title: string;
  review: { question: PublicQuestion; selected_option_id: string; correct_option_id: string; explanation: string; related_movie_id: number | null }[];
};
