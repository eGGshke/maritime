// Copyright (c) 2016 The UUV Simulator Authors.
// All rights reserved.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

// Copyright (c) 2019 Rhys Mainwaring. Adapted from the Gazebo tutorial for Metal.
#include <metal_stdlib>
using namespace metal;
struct Vertex {
  float4 position [[attribute(VES_POSITION)]];
  float2 uv [[attribute(VES_TEXTURE_COORDINATES0)]];
};
struct Out {
  float4 pos [[position]];
  float3 B, T, N, eye, sea;
  float2 uv;
};
struct Params {
  float4x4 worldviewproj_matrix;
  float3 camera_position_object_space;
  float3 amplitude, wavenumber, omega, steepness;
  float2 dir0, dir1, dir2, bumpScale, bumpSpeed;
  float rescale, tau, t;
  int Nwaves;
};
vertex Out main_metal(Vertex v [[stage_in]], constant Params &p [[buffer(PARAMETER_SLOT)]]) {
  float3 pos = v.position.xyz;
  float3 B(1,0,0), T(0,1,0), N(0,0,1);
  float2 dirs[3] = {p.dir0, p.dir1, p.dir2};
  for (int i=0; i<min(3,p.Nwaves); ++i) {
    float2 d = dirs[i];
    float k = p.wavenumber[i];
    float phase = dot(d,v.position.xy)*k - p.omega[i]*p.t;
    float a = p.amplitude[i]*(1.0f-exp(-p.t/max(p.tau,0.001f)));
    float s = a*sin(phase), c = a*cos(phase), q = p.steepness[i];
    pos += float3(-q*s*d,c);
    float3 ds = float3(-q*k*c*d, -k*s);
    B += d.x*ds;
    T += d.y*ds;
    N += float3(k*s*d,-q*k*c);
  }
  Out o;
  o.pos = p.worldviewproj_matrix * float4(pos,1);
  o.B = normalize(B)*p.rescale;
  o.T = normalize(T)*p.rescale;
  o.N = normalize(N);
  o.sea = float3(pos.xy,p.t); o.eye = pos-p.camera_position_object_space;
  o.uv = v.uv*p.bumpScale + p.t*p.bumpSpeed;
  return o;
}
