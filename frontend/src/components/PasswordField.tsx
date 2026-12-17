import { useState } from "react";
import { IconButton, InputAdornment, TextField, type TextFieldProps } from "@mui/material";
import Visibility from "@mui/icons-material/Visibility";
import VisibilityOff from "@mui/icons-material/VisibilityOff";

export const NON_ENGLISH_WARNING = "در رمز عبور نویسهٔ غیرانگلیسی وارد شده است؛ شاید صفحه‌کلید روی انگلیسی نیست.";

/** A password input with a show/hide button and a non-blocking hint when a non-ASCII character (typically a Persian
 * keyboard layout) was typed. The value is never altered. */
export function PasswordField(props: Omit<TextFieldProps, "type">) {
  const [show, setShow] = useState(false);
  const { helperText, slotProps, ...rest } = props;
  const nonEnglish = typeof props.value === "string" && /[^\u0000-\u007F]/.test(props.value);
  const hint = nonEnglish ? (helperText ? <>{helperText} {NON_ENGLISH_WARNING}</> : NON_ENGLISH_WARNING) : helperText;
  return (
    <TextField
      {...rest}
      type={show ? "text" : "password"}
      helperText={hint}
      slotProps={{
        ...slotProps,
        input: {
          endAdornment: (
            <InputAdornment position="end">
              <IconButton edge="end" aria-label={show ? "پنهان کردن رمز عبور" : "نمایش رمز عبور"} onClick={() => setShow((v) => !v)}
                onMouseDown={(e) => e.preventDefault()}>
                {show ? <VisibilityOff /> : <Visibility />}
              </IconButton>
            </InputAdornment>
          ),
        },
      }}
    />
  );
}
