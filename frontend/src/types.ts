import type { components } from './api/schema'
type S = components['schemas']
export type Role = 'volunteer' | 'shelter' | 'point' | 'coordinator'
export type Site = S['Site']
export type Stock = S['StockRow']
export type Need = S['NeedRow']
export type Status = S['ClaimStatus']
export type Claim = S['Claim']
export type Region = S['RegionSummary']
export type Board = S['Board']
export type Volunteer = S['VolunteerSummary']
export type Health = S['InvariantReport']
export type Alert = S['Alert']
export type Stop = S['SuggestedStop']
export type Draft = S['IntakePreview']
export interface User {
  id: string
  name: string
  role: Role
  region: string
}
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message)
  }
}
