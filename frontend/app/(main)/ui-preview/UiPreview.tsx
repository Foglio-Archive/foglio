"use client";

import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";

export function UiPreview() {
  const [open, setOpen] = useState(false);
  const toast = useToast();

  return (
    <section className="flex flex-col gap-10 py-12">
      <h1 className="text-3xl font-bold">공통 UI 견본</h1>

      <div className="flex gap-4">
        <Button onClick={() => setOpen(true)}>모달 열기</Button>
        <Button variant="secondary" onClick={() => toast("저장했어요.")}>
          토스트
        </Button>
        <Button variant="ghost" onClick={() => toast("저장하지 못했어요.", "error")}>
          오류 토스트
        </Button>
        <Button disabled>비활성</Button>
      </div>

      <div className="grid grid-cols-3 gap-6">
        <div className="flex flex-col gap-3">
          <Skeleton className="h-60" />
          <Skeleton className="h-5 w-2/3" />
        </div>
        <EmptyState message="아직 관람한 영화가 없어요." action={<Button variant="secondary">영화 탐색하기</Button>} />
        <ErrorState message="정보를 불러오지 못했어요." onRetry={() => toast("다시 불러오는 중이에요.")} />
      </div>

      <p className="font-ticket text-3xl">FOGLIO CINEMA TICKET NO. 000032 2025.02.14</p>

      <Modal
        open={open}
        title="관람 기록을 해제할까요?"
        onClose={() => setOpen(false)}
        actions={
          <>
            <Button variant="secondary" onClick={() => setOpen(false)}>
              취소
            </Button>
            <Button
              onClick={() => {
                setOpen(false);
                toast("관람 기록을 해제했어요.");
              }}
            >
              해제
            </Button>
          </>
        }
      >
        티켓과 개인 별점도 함께 삭제돼요.
      </Modal>
    </section>
  );
}
