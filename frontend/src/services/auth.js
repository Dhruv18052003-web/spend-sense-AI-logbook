import api from "./api";

export const loginUser = async (data) => {
  const response = await api.post("auth/login/", data);

  localStorage.setItem("accessToken", response.data.access);
  localStorage.setItem("refreshToken", response.data.refresh);

  return response.data;
};

export const registerUser = async (data) => {
  // Send the browser's IANA time zone (e.g. "Europe/Rome") so "today" is per user.
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const response = await api.post("users/register/", { timezone, ...data });
  return response.data;
};
