import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { twMerge } from "tailwind-merge";
const variants = cva(
  "btn inline-flex items-center justify-center gap-2 font-medium transition-colors disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "primary",
        outline: "outline-btn",
        ghost: "ghost",
        destructive: "danger",
      },
    },
    defaultVariants: { variant: "default" },
  },
);
type Props = ButtonHTMLAttributes<HTMLButtonElement> &
  VariantProps<typeof variants>;
export const Button = forwardRef<HTMLButtonElement, Props>(
  ({ variant, className, type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={twMerge(variants({ variant }), className)}
      {...props}
    />
  ),
);
Button.displayName = "Button";
