import { useId } from 'react';
import { StatusDot } from "./StatusDot";
import "./atoms.css";

export function Row({ dot, title, sub, meta, label, selected = false, expanded, onOpen, trailing, readOnly = false, userContent = false, className = "" }) {
  const subId = useId();
  const description = label && sub ? subId : undefined;
  const content = <><span className="ui-row-title">{title}</span>{sub && <span className="ui-row-sub" id={description}>{sub}</span>}</>;
  // userContent 标记承载用户自己内容的行，静止画面清点（restBudget）据此排除
  return <div data-user-content={userContent ? "" : undefined} className={`ui-row ${selected ? "is-selected" : ""} ${typeof dot === "string" && dot.startsWith("forgotten") ? "ui-row-forgotten" : ""} ${className}`}>
    {typeof dot === "string" ? <StatusDot state={dot} /> : dot}
    {readOnly ? <span className="ui-row-open">{content}</span> : <button type="button" className="ui-row-open" aria-label={label ?? (typeof title === "string" ? `${title}${sub ? ` ${sub}` : ""}` : undefined)} aria-describedby={description} aria-pressed={selected} aria-expanded={expanded} onClick={onOpen}>{content}</button>}
    {trailing}{meta && <span className="ui-row-meta">{meta}</span>}
  </div>;
}

export default Row;
