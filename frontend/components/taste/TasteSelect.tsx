"use client";

import { Dropdown } from "@/components/discover/CollectionControls";
import styles from "./Taste.module.css";

type Option = { value: string; label: string };

// 탐색 필터와 같은 드롭다운: 버튼을 누르면 사이트 스타일 목록이 열리고, 선택한 항목은 칸이 칠해진다.
// 선택지는 라디오라서 화살표 키로 고를 수 있고, ESC나 바깥 클릭으로 닫힌다.
const classes = { dropdown: styles.selectWrap, chip: styles.selectControl, chipActive: "", panel: styles.selectPanel };

export function TasteSelect({ label, value, options, onChange }: { label: string; value: string; options: Option[]; onChange: (value: string) => void }) {
  const current = options.find((option) => option.value === value)?.label ?? label;
  return <Dropdown classes={classes} label={current} closeOnSelect>
    <div role="radiogroup" aria-label={label} className={styles.selectOptions}>
      {options.map((option) => (
        <label key={option.value} className={styles.selectOption}>
          <input type="radio" name={label} checked={option.value === value} onChange={() => onChange(option.value)} />
          {option.label}
        </label>
      ))}
    </div>
  </Dropdown>;
}
