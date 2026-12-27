import { Loader2 } from 'lucide-react';
import { cn } from '../../lib/cn';

export function Spinner({ className, size = 16 }: { className?: string; size?: number }) {
  return <Loader2 aria-hidden="true" size={size} strokeWidth={1.5} className={cn('animate-spin', className)} />;
}
