import axios from 'axios';

let baseURL = import.meta.env.VITE_API_URL || 'https://afolabi-cmms-project.onrender.com';
if (baseURL && !baseURL.endsWith('/api')) {
  baseURL += '/api';
} else if (!baseURL) {
  baseURL = 'https://afolabi-cmms-project.onrender.com/api';
}

const api = axios.create({
  baseURL,
});

export const getUploadUrl = (path: string): string => {
  if (/^https?:\/\//i.test(path)) return path;
  return new URL(path, new URL(baseURL).origin).toString();
};

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
  if (token) {
    config.headers = config.headers || {};
    config.headers['Authorization'] = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response.data,
  async (error) => {
    const originalRequest = error.config;
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;
      try {
        const refreshToken = localStorage.getItem('refresh_token');
        if (refreshToken) {
          const res = await axios.post(`${baseURL}/auth/refresh`, { refresh_token: refreshToken });
          localStorage.setItem('access_token', res.data.access_token);
          if (res.data.refresh_token) {
            localStorage.setItem('refresh_token', res.data.refresh_token);
          }
          return api(originalRequest);
        }
      } catch (e) {
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  }
);

export default api;
