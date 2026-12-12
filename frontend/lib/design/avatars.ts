// 기본 프로필 이미지 8종(users.avatar_id 1~8). 이름은 선택 창의 접근성 이름으로 쓴다.
export const AVATARS: readonly { id: number; name: string }[] = [
  { id: 1, name: "노을 구름" },
  { id: 2, name: "카메라" },
  { id: 3, name: "산 노을" },
  { id: 4, name: "은하수" },
  { id: 5, name: "극장" },
  { id: 6, name: "바다" },
  { id: 7, name: "비 오는 밤거리" },
  { id: 8, name: "필름 릴" },
];

// 범위 밖이거나 아직 모르는 값은 1번 이미지로 보여 준다.
export const avatarSrc = (id: number | null | undefined) =>
  `/avatars/${id && Number.isInteger(id) && id >= 1 && id <= AVATARS.length ? id : 1}.png`;
