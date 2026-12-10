"use client";

import styles from "./Taste.module.css";

type Option = { value: string; label: string };

// 키보드 조작은 기본 select에 맡기고 선택 문구 옆 화살표 위치를 공통으로 맞춘다.
export function TasteSelect({ label, value, options, onChange }: { label: string; value: string; options: Option[]; onChange: (value: string) => void }) {
  return <div className={styles.selectControl}>
    <select className={styles.select} aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}>{options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select>
    <span aria-hidden="true" className={styles.selectText}>{options.find((option) => option.value === value)?.label}<span className={styles.selectArrow} /></span>
  </div>;
}
