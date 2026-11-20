import { Icon } from "./Icon";
import "./atoms.css";

// 四种可点样子各对应一种行为：primary 这一屏最该做的事，outline 次要动作，row 打开下一层或跳转，link 句子里的动作
const VARIANTS = ["primary", "outline", "row", "link"];

export function Button({ variant, type = "button", className, children, ...props }) {
  if (!VARIANTS.includes(variant)) throw new Error(`Button variant must be one of ${VARIANTS.join(", ")}, received ${String(variant)}`);
  const classes = ["ui-button", `ui-button-${variant}`, className].filter(Boolean).join(" ");
  return <button {...props} type={type} className={classes}>
    {variant === "row" ? <><span className="ui-button-label">{children}</span><Icon name="chevron-right" size={16} className="ui-button-arrow" /></> : children}
  </button>;
}

export default Button;
