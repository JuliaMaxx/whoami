import { ComponentProps, ReactNode } from 'react';

// Every <button> prop, the ref included (React 19 passes it as a prop).
type Props = ComponentProps<'button'> & {
  children: ReactNode;
  variant?: keyof typeof variants;
};

const variants = {
  primary: 'ui-button-primary',
  secondary: 'ui-button-secondary',
  // Something that cannot be undone, e.g. deleting a draft.
  danger: 'ui-button-danger',
};

function Button({
  children,
  className = '',
  type = 'button',
  variant = 'primary',
  ...props
}: Props) {
  return (
    <button
      type={type}
      className={`ui-button-base ${variants[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

export default Button;
