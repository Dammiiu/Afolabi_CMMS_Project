import api from './client';
import { MaintenanceRequest, PaginatedResponse, RequestStatus, TriageResult } from '../types';

export const getRequests = (params?: any): Promise<PaginatedResponse<MaintenanceRequest>> => 
  api.get('/requests', { params });

export const getAllRequests = async (): Promise<MaintenanceRequest[]> => {
  const pageSize = 100;
  const firstPage = await getRequests({ skip: 0, limit: pageSize });
  const requests = firstPage.items;

  for (let skip = requests.length; skip < firstPage.total; skip += pageSize) {
    const page = await getRequests({ skip, limit: pageSize });
    requests.push(...page.items);
  }

  return requests;
};

export const getRequest = (id: number): Promise<MaintenanceRequest> => 
  api.get(`/requests/${id}`);

export const createRequest = (data: any): Promise<MaintenanceRequest> => 
  api.post('/requests', data);

export const updateRequest = (id: number, data: any): Promise<MaintenanceRequest> => 
  api.patch(`/requests/${id}`, data);

export const triageRequest = (id: number, data: any): Promise<MaintenanceRequest> => 
  api.patch(`/requests/${id}/triage`, data);

export const updateRequestStatus = (
  id: number,
  status: RequestStatus
): Promise<{ message: string; work_order_id?: number }> =>
  api.patch(`/requests/${id}/status`, { status });

export const uploadPhoto = (id: number, file: File): Promise<MaintenanceRequest> => {
  const formData = new FormData();
  formData.append('file', file);
  return api.post(`/requests/${id}/upload-photo`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};
