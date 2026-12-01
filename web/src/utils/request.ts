import axios, {
  type AxiosRequestConfig,
  type InternalAxiosRequestConfig,
} from 'axios'
import { clearAuthSession, getAuthToken } from '@/utils/auth'

const instance = axios.create({
  baseURL: import.meta.env.VITE_BASE_URL || '/v1',
  timeout: 60000,
})

const successCodes = new Set([0, 200])

export type ResponseDataType<T = unknown> = {
  code: number
  success: boolean
  msg?: string
  data?: T
}

export type ApiError = Error & { code?: number; status?: number }

export const isSuccessCode = (code?: number) =>
  typeof code === 'number' && successCodes.has(code)

const startInterceptors = (
  config: InternalAxiosRequestConfig,
): InternalAxiosRequestConfig => {
  const token = getAuthToken()
  if (token) config.headers.Authorization = `Bearer ${token}`

  const isFormData =
    typeof FormData !== 'undefined' && config.data instanceof FormData
  if (!isFormData && !config.headers['content-type']) {
    config.headers['content-type'] = 'application/json'
  }
  return config
}

instance.interceptors.request.use(startInterceptors)

instance.interceptors.response.use(
  (response) => {
    const payload = response.data as ResponseDataType | undefined
    if (payload && typeof payload.code === 'number') {
      if (!isSuccessCode(payload.code)) {
        if (payload.code === 401) clearAuthSession()
        const error = new Error(payload.msg || '请求失败') as ApiError
        error.code = payload.code
        error.status = response.status
        return Promise.reject(error)
      }
      return payload.data
    }
    return response.data
  },
  (error: unknown) => {
    if (axios.isAxiosError(error) && error.response?.status === 401) {
      clearAuthSession()
    }
    return Promise.reject(error)
  },
)

export const APIRequest = <T = unknown, U = unknown>(
  config: AxiosRequestConfig<U>,
): Promise<T> => instance.request<T, T>(config) as unknown as Promise<T>
