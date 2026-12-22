import api from "./api";

export const fetchRecords = async (limit = 50, offset = 0) => {
  const response = await api.get("records/", { params: { limit, offset } });
  return response.data;
};

export const fetchCategories = async () => {
  const response = await api.get("records/categories/");
  return response.data.results;
};

export const updateRecord = async (id, changes) => {
  const response = await api.patch(`records/${id}/`, changes);
  return response.data;
};

export const deleteRecord = async (id) => {
  const response = await api.delete(`records/${id}/`);
  return response.data;
};

// Turns a DRF error response into one readable sentence.
export const apiErrorMessage = (error, fallback) => {
  const data = error?.response?.data;
  if (data && typeof data === "object") {
    const first = Object.values(data)[0];
    if (Array.isArray(first) && first.length > 0) return String(first[0]);
    if (typeof first === "string") return first;
  }
  return fallback;
};
