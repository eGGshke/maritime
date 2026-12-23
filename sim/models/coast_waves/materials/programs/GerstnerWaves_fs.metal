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

// Adapted from the Gazebo tutorial for Metal.
#include <metal_stdlib>
using namespace metal;
struct Input {
  float3 B, T, N, eye, sea;
  float2 uv;
};
struct Params {
  float4 deepColor, shallowColor;
  float fresnelPower, hdrMultiplier;
};
// Short wind ripples. Use a smooth noise gradient to avoid depending on
// the compressed normal texture being supported by the active Metal device.
float hash21(float2 cell) {
  float3 a = fract(float3(cell.xyx)*float3(0.1031f, 0.11369f, 0.13787f));
  a += dot(a, a.yzx+19.19f);
  return fract((a.x+a.y)*a.z);
}
float2 ripples(float2 pt) {
  float2 id = floor(pt), f = fract(pt), u = f*f*(3.f-2.f*f);
  float a = hash21(id), b = hash21(id+float2(1,0));
  float c = hash21(id+float2(0,1)), d = hash21(id+1.f);
  return 6.f*f*(1.f-f)*float2(mix(b-a,d-c,u.y),mix(c-a,d-b,u.x));
}
fragment float4 main_metal(Input v [[stage_in]],
  texture2d<float> bump [[texture(0)]], sampler bs [[sampler(0)]],
  texturecube<float> sky [[texture(1)]], sampler cs [[sampler(1)]],
  constant Params &p [[buffer(PARAMETER_SLOT)]]) {
  // Combine two moving ripples at different scales in world space.
  float2 a = v.sea.xy * float2(0.103f,0.158f);
  float2 b = float2(a.x+a.y, a.x-a.y)*0.46f;
  float2 slope = bump.sample(bs, a + float2(0.041f,-0.009f)*v.sea.z).rg * 2.0f - 1.0f;
  slope += bump.sample(bs, b + float2(-0.02f,0.018f)*v.sea.z).rg * 2.0f - 1.0f;
  float3 normal = normalize(v.N + 1.15f*(v.B*slope.x + v.T*slope.y));
  float time = v.sea.z;
  float2 uv = v.sea.xy;
  float2 w = float2(uv.x*0.81f+uv.y*0.59f,uv.y*0.81f-uv.x*0.59f);
  float2 n = 0.075f*ripples(w*float2(3.2f,1.35f)-float2(time*0.92f,0));
  n += 0.045f*ripples(uv*float2(7.7f,4.2f)+float2(-time*1.6f,time*0.55f));
  n += 0.022f*ripples(w*float2(17.5f,11.8f)-float2(time*2.9f,time*0.83f));
  float footprint = max(length(dfdx(uv)),length(dfdy(uv)));
  normal = normalize(normal + float3(n,0.f)/(1.f+4.f*footprint));
  float3 eye = normalize(v.eye);
  float3 ray = reflect(eye,normal);
  float3 env = sky.sample(cs,float3(ray.xy,-ray.z)).rgb;
  float facing = saturate(abs(dot(eye,normal)));
  float fresnel = 0.045f + 0.88f*pow(1.0f-facing, max(2.0f,p.fresnelPower*0.78f));
  float3 body = mix(p.deepColor.rgb,p.shallowColor.rgb,0.75f)*0.75f;
  float3 skyLight = mix(float3(0.65f,0.81f,0.91f),float3(0.20f,0.44f,0.68f),saturate(ray.z));
  float3 color = mix(body, mix(skyLight,env,p.hdrMultiplier),fresnel);
  float sun = pow(saturate(dot(ray,normalize(float3(0.5f,-0.1f,0.9f)))),240.0f);
  return float4(color+float3(1.0f,0.89f,0.65f)*sun,1.0f);
}
