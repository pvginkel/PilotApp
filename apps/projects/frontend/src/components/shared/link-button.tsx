/**
 * The link icon, Lucide's link (F187): a press copies the thing's full link, as plain text and, as
 * HTML, under the thing's name (F187.3), a copy button as every other is (copy-button.tsx). On a
 * phone's done line it is the menu's row *Copy link*.
 */

import { Link } from 'lucide-react';
import { CopyButton } from '@/components/shared/copy-button';

interface LinkButtonProps {
  /** The thing's full link. */
  link: string;
  /** The thing's name, as a link to it is drawn. */
  name: string;
  label?: string;
  role?: 'menuitem';
  className?: string;
  testId: string;
}

export function LinkButton({ link, name, label, role, className, testId }: LinkButtonProps) {
  return (
    <CopyButton
      content={{ link, name }}
      title="Copy the link"
      noun="link"
      icon={Link}
      label={label}
      role={role}
      className={className}
      testId={testId}
    />
  );
}
