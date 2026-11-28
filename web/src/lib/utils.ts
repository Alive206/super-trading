import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

// 合并类名并解决 Tailwind 冲突。shadcn 组件与业务代码统一使用这一个函数。
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
