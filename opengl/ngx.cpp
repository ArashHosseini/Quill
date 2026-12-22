// One NGX session per viewer. OpenGL and Vulkan share dedicated device-local images.
#define GL_GLEXT_PROTOTYPES
#ifdef _WIN32
#define VK_USE_PLATFORM_WIN32_KHR
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <GL/gl.h>
#include <GL/glext.h>
#define BRIDGE_API extern "C" __declspec(dllexport)
#else
#include <GL/glx.h>
#define BRIDGE_API extern "C"
#endif
#include <vulkan/vulkan.h>
#include <nvsdk_ngx_helpers_vk.h>
#include <nvsdk_ngx_helpers_dlssd_vk.h>
#include <nvsdk_ngx_helpers_dlssg_vk.h>
#include <cmath>
#include <vector>
#include <stdexcept>
#include <cstring>
#include <cstdio>


namespace {
VkInstance instance;
VkPhysicalDevice gpu;
VkDevice device;
VkQueue queue;
uint32_t family;
VkCommandPool pool;
VkCommandBuffer cmd;
NVSDK_NGX_Parameter *params;
NVSDK_NGX_Handle *feature, *generator;
NVSDK_NGX_Parameter *fgParams;
bool initialized;
int caps;
char error[512];
void check(int result, const char* op) {
    if (result) {
        char msg[480];
        snprintf(msg,sizeof(msg),"%.400s failed (0x%x)",op,result);
        throw std::runtime_error(msg);
    }
}
#define VK(f) check((f),#f)
#define NGX(f) do { auto r=(f); if (NVSDK_NGX_FAILED(r)) check(r,#f); } while(0)
#define CATCH catch(const std::exception& e){snprintf(error,sizeof(error),"%s",e.what());return -1;}
template<class T> T proc(const char* name) {
#ifdef _WIN32
    auto p=wglGetProcAddress(name);
    // Some ICDs return a non-null sentinel for a missing function.
    if(reinterpret_cast<uintptr_t>(p)<=3 || reinterpret_cast<intptr_t>(p)==-1) p=nullptr;
#else
    auto p=glXGetProcAddressARB((const GLubyte*)name);
#endif
    if (!p) throw std::runtime_error(name);
    return reinterpret_cast<T>(p);
}
#define GL(f) proc<decltype(&f)>(#f)
void init(const wchar_t* runtime,const wchar_t* cache) {
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName="GNM portrait";
    app.apiVersion=VK_API_VERSION_1_3;
    VkInstanceCreateInfo ci{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ci.pApplicationInfo=&app;
    VK(vkCreateInstance(&ci,nullptr,&instance));
    uint32_t count=0;
    VK(vkEnumeratePhysicalDevices(instance,&count,nullptr));
    std::vector<VkPhysicalDevice> list(count);
    VK(vkEnumeratePhysicalDevices(instance,&count,list.data()));
    GLubyte uuid[VK_UUID_SIZE];
    GL(glGetUnsignedBytei_vEXT)(GL_DEVICE_UUID_EXT,0,uuid);
    for(auto g:list) {
        VkPhysicalDeviceIDProperties id{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ID_PROPERTIES};
        VkPhysicalDeviceProperties2 p{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,&id};
        vkGetPhysicalDeviceProperties2(g,&p);
        if(p.properties.vendorID==0x10de && !memcmp(id.deviceUUID,uuid,sizeof(uuid))) gpu=g;
    }
    if(!gpu) throw std::runtime_error("No NVIDIA Vulkan adapter matching OpenGL");
    vkGetPhysicalDeviceQueueFamilyProperties(gpu,&count,nullptr);
    std::vector<VkQueueFamilyProperties> props(count);
    vkGetPhysicalDeviceQueueFamilyProperties(gpu,&count,props.data());
    for(family=0;family<count;family++) if((props[family].queueFlags&3)==3)break;
    if(family==count) throw std::runtime_error("Missing graphics/compute queue");
    float priority=1;
    VkDeviceQueueCreateInfo qc{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qc.queueFamilyIndex=family; qc.queueCount=1; qc.pQueuePriorities=&priority;
    VkPhysicalDeviceVulkan13Features f13{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES};
    VkPhysicalDeviceVulkan12Features f12{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES,&f13};
    VkPhysicalDeviceVulkan11Features f11{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES,&f12};
    VkPhysicalDeviceFeatures2 f{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2,&f11};
    vkGetPhysicalDeviceFeatures2(gpu,&f);
    const char* ext[]={
#ifdef _WIN32
        VK_KHR_EXTERNAL_MEMORY_WIN32_EXTENSION_NAME, VK_KHR_EXTERNAL_SEMAPHORE_WIN32_EXTENSION_NAME,
#else
        VK_KHR_EXTERNAL_MEMORY_FD_EXTENSION_NAME, VK_KHR_EXTERNAL_SEMAPHORE_FD_EXTENSION_NAME,
#endif
        "VK_KHR_push_descriptor","VK_NVX_binary_import","VK_NVX_image_view_handle"};
    VkDeviceCreateInfo dc{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,&f};
    dc.queueCreateInfoCount=1; dc.pQueueCreateInfos=&qc;
    dc.ppEnabledExtensionNames=ext; dc.enabledExtensionCount=sizeof(ext)/sizeof(*ext);
    VK(vkCreateDevice(gpu,&dc,nullptr,&device));
    vkGetDeviceQueue(device,family,0,&queue);
    VkCommandPoolCreateInfo pc{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    pc.queueFamilyIndex=family; pc.flags=VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    VK(vkCreateCommandPool(device,&pc,nullptr,&pool));
    VkCommandBufferAllocateInfo ac{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    ac.commandPool=pool; ac.commandBufferCount=1;
    VK(vkAllocateCommandBuffers(device,&ac,&cmd));
    NVSDK_NGX_FeatureCommonInfo common{};
    common.PathListInfo={&runtime,1};
    NGX(NVSDK_NGX_VULKAN_Init_with_ProjectID("3a7d34a2-22f1-46cf-a0ff-9a9d8c077717",
        NVSDK_NGX_ENGINE_TYPE_CUSTOM,"1.0",cache,instance,gpu,device,
        vkGetInstanceProcAddr,vkGetDeviceProcAddr,&common));
    initialized=true;
    NGX(NVSDK_NGX_VULKAN_GetCapabilityParameters(&params));
    int sr=0,rr=0,fg=0;
    params->Get(NVSDK_NGX_Parameter_SuperSampling_Available,&sr);
    params->Get(NVSDK_NGX_Parameter_SuperSamplingDenoising_Available,&rr);
    params->Get(NVSDK_NGX_Parameter_FrameGeneration_Available,&fg);
    caps=(sr?1:0)|(rr?2:0)|(fg?4:0);
    fprintf(stderr,"NVIDIA NGX availability: DLSS %d, Ray Reconstruction %d, Frame Generation %d\n",sr,rr,fg);
}
}
BRIDGE_API const char* ngx_error(){return error;}
BRIDGE_API int ngx_init(const wchar_t* path,const wchar_t* cache) try {
    init(path,cache);
    return caps;
} CATCH
namespace {
const VkImageSubresourceRange range{VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};
template<class T> T deviceProc(const char* name) {
    auto p = vkGetDeviceProcAddr(device,name);
    if (!p) throw std::runtime_error(name);
    return reinterpret_cast<T>(p);
}

#ifdef _WIN32
constexpr auto memoryType=VK_EXTERNAL_MEMORY_HANDLE_TYPE_OPAQUE_WIN32_BIT;
constexpr auto semaphoreType=VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_OPAQUE_WIN32_BIT;
// GL keeps a reference to the imported payload but does not own the NT handle.
struct ExportHandle {
    HANDLE value=nullptr;
    ~ExportHandle(){ if(value) CloseHandle(value); }
};
void importMemory(GLuint object,VkDeviceMemory memory,VkDeviceSize size) {
    VkMemoryGetWin32HandleInfoKHR get{VK_STRUCTURE_TYPE_MEMORY_GET_WIN32_HANDLE_INFO_KHR};
    get.memory=memory; get.handleType=memoryType;
    ExportHandle handle;
    auto exportMemory=deviceProc<PFN_vkGetMemoryWin32HandleKHR>("vkGetMemoryWin32HandleKHR");
    VK(exportMemory(device,&get,&handle.value));
    GL(glImportMemoryWin32HandleEXT)(object,size,GL_HANDLE_TYPE_OPAQUE_WIN32_EXT,handle.value);
}
void importSemaphore(GLuint gl,VkSemaphore vk) {
    VkSemaphoreGetWin32HandleInfoKHR get{VK_STRUCTURE_TYPE_SEMAPHORE_GET_WIN32_HANDLE_INFO_KHR};
    get.semaphore=vk; get.handleType=semaphoreType;
    ExportHandle handle;
    auto exportSemaphore=deviceProc<PFN_vkGetSemaphoreWin32HandleKHR>("vkGetSemaphoreWin32HandleKHR");
    VK(exportSemaphore(device,&get,&handle.value));
    GL(glImportSemaphoreWin32HandleEXT)(gl,GL_HANDLE_TYPE_OPAQUE_WIN32_EXT,handle.value);
}
#else
constexpr auto memoryType=VK_EXTERNAL_MEMORY_HANDLE_TYPE_OPAQUE_FD_BIT;
constexpr auto semaphoreType=VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_OPAQUE_FD_BIT;
void importMemory(GLuint object,VkDeviceMemory memory,VkDeviceSize size) {
    VkMemoryGetFdInfoKHR get{VK_STRUCTURE_TYPE_MEMORY_GET_FD_INFO_KHR};
    get.memory=memory; get.handleType=memoryType;
    auto import=GL(glImportMemoryFdEXT);
    auto exportMemory=deviceProc<PFN_vkGetMemoryFdKHR>("vkGetMemoryFdKHR");
    int fd=-1;
    VK(exportMemory(device,&get,&fd));
    import(object,size,GL_HANDLE_TYPE_OPAQUE_FD_EXT,fd);
}
void importSemaphore(GLuint gl,VkSemaphore vk) {
    VkSemaphoreGetFdInfoKHR get{VK_STRUCTURE_TYPE_SEMAPHORE_GET_FD_INFO_KHR};
    get.semaphore=vk; get.handleType=semaphoreType;
    auto import=GL(glImportSemaphoreFdEXT);
    auto exportSemaphore=deviceProc<PFN_vkGetSemaphoreFdKHR>("vkGetSemaphoreFdKHR");
    int fd=-1;
    VK(exportSemaphore(device,&get,&fd));
    import(gl,GL_HANDLE_TYPE_OPAQUE_FD_EXT,fd);
}
#endif

struct SharedImage {
    VkImage image;
    VkDeviceMemory memory;
    VkImageView view;
    GLuint texture,object;
    NVSDK_NGX_Resource_VK resource;
    void create(unsigned w,unsigned h,VkFormat format,GLenum internal,bool output) {
        VkExternalMemoryImageCreateInfo external{VK_STRUCTURE_TYPE_EXTERNAL_MEMORY_IMAGE_CREATE_INFO};
        external.handleTypes=memoryType;
        VkImageCreateInfo ic{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,&external};
        ic.imageType=VK_IMAGE_TYPE_2D; ic.extent={w,h,1}; ic.mipLevels=ic.arrayLayers=1;
        ic.samples=VK_SAMPLE_COUNT_1_BIT; ic.format=format;
        ic.usage=VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_STORAGE_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|
                 VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;
        VK(vkCreateImage(device,&ic,nullptr,&image));
        VkMemoryRequirements req;
        vkGetImageMemoryRequirements(device,image,&req);
        VkPhysicalDeviceMemoryProperties types;
        vkGetPhysicalDeviceMemoryProperties(gpu,&types);
        VkMemoryDedicatedAllocateInfo dedicated{VK_STRUCTURE_TYPE_MEMORY_DEDICATED_ALLOCATE_INFO};
        dedicated.image=image;
        VkExportMemoryAllocateInfo ex{VK_STRUCTURE_TYPE_EXPORT_MEMORY_ALLOCATE_INFO,&dedicated};
        ex.handleTypes=external.handleTypes;
        VkMemoryAllocateInfo alloc{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,&ex};
        alloc.allocationSize=req.size;
        for(unsigned i=0;;i++) {
            if(i==types.memoryTypeCount) throw std::runtime_error("No local image memory");
            if((req.memoryTypeBits&(1u<<i)) && (types.memoryTypes[i].propertyFlags&VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)){
                alloc.memoryTypeIndex=i; break;
            }
        }
        VK(vkAllocateMemory(device,&alloc,nullptr,&memory));
        VK(vkBindImageMemory(device,image,memory,0));
        VkImageViewCreateInfo vc{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};
        vc.viewType=VK_IMAGE_VIEW_TYPE_2D; vc.image=image; vc.format=format; vc.subresourceRange=range;
        VK(vkCreateImageView(device,&vc,nullptr,&view));
        resource=NVSDK_NGX_Create_ImageView_Resource_VK(view,image,range,format,w,h,output);
        GL(glCreateMemoryObjectsEXT)(1,&object);
        GLint yes=1;
        GL(glMemoryObjectParameterivEXT)(object,GL_DEDICATED_MEMORY_OBJECT_EXT,&yes);
        importMemory(object,memory,req.size);
        GLint old;
        glGetIntegerv(GL_TEXTURE_BINDING_2D,&old);
        glGenTextures(1,&texture);
        glBindTexture(GL_TEXTURE_2D,texture);
        GL(glTexStorageMem2DEXT)(GL_TEXTURE_2D,1,internal,w,h,object,0);
        glBindTexture(GL_TEXTURE_2D,old);
        check(glGetError(),"Import GL image");
    }
    void destroy() {
        if(texture) glDeleteTextures(1,&texture);
        if(object) GL(glDeleteMemoryObjectsEXT)(1,&object);
        vkDestroyImageView(device,view,nullptr);
        vkDestroyImage(device,image,nullptr);
        vkFreeMemory(device,memory,nullptr);
        *this={};
    }
};
struct Sync {
    VkSemaphore vk;
    GLuint gl;
    void create() {
        VkExportSemaphoreCreateInfo external{VK_STRUCTURE_TYPE_EXPORT_SEMAPHORE_CREATE_INFO};
        external.handleTypes=semaphoreType;
        VkSemaphoreCreateInfo sc{VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO,&external};
        VK(vkCreateSemaphore(device,&sc,nullptr,&vk));
        GL(glGenSemaphoresEXT)(1,&gl);
        importSemaphore(gl,vk);
        check(glGetError(),"Import GL semaphore");
    }
    void destroy(){
        if(gl) GL(glDeleteSemaphoresEXT)(1,&gl);
        vkDestroySemaphore(device,vk,nullptr);
        *this={};
    }
} inputReady,outputReady;
SharedImage images[8];
GLuint names[8];
GLenum layouts[8];
unsigned count,width,height,outW,outH;
bool reconstruction;

void begin() {
    VK(vkQueueWaitIdle(queue));
    VK(vkResetCommandBuffer(cmd,0));
    VkCommandBufferBeginInfo bc{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    VK(vkBeginCommandBuffer(cmd,&bc));
}
void transfer(bool toGL,bool initial=false) {
    VkImageMemoryBarrier barriers[8]{};
    for(unsigned i=0;i<count;i++){
        auto &b=barriers[i];
        b.sType=VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER;
        b.oldLayout=initial?VK_IMAGE_LAYOUT_UNDEFINED:VK_IMAGE_LAYOUT_GENERAL;
        b.newLayout=VK_IMAGE_LAYOUT_GENERAL;
        b.srcQueueFamilyIndex=toGL?family:VK_QUEUE_FAMILY_EXTERNAL;
        b.dstQueueFamilyIndex=toGL?VK_QUEUE_FAMILY_EXTERNAL:family;
        b.subresourceRange=range; b.image=images[i].image;
        if(!initial && toGL)b.srcAccessMask=VK_ACCESS_MEMORY_WRITE_BIT|VK_ACCESS_MEMORY_READ_BIT;
        if(!toGL)b.dstAccessMask=VK_ACCESS_MEMORY_READ_BIT|VK_ACCESS_MEMORY_WRITE_BIT;
    }
    vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
                         0,0,nullptr,0,nullptr,count,barriers);
}
void submit(bool initial=false) {
    transfer(true,initial);
    VK(vkEndCommandBuffer(cmd));
    VkPipelineStageFlags stage=VK_PIPELINE_STAGE_ALL_COMMANDS_BIT;
    VkSubmitInfo s{VK_STRUCTURE_TYPE_SUBMIT_INFO};
    s.commandBufferCount=1; s.pCommandBuffers=&cmd;
    s.waitSemaphoreCount=initial?0:1; s.pWaitSemaphores=&inputReady.vk; s.pWaitDstStageMask=&stage;
    s.signalSemaphoreCount=1; s.pSignalSemaphores=&outputReady.vk;
    VK(vkQueueSubmit(queue,1,&s,VK_NULL_HANDLE));
    GL(glWaitSemaphoreEXT)(outputReady.gl,0,nullptr,count,names,layouts);
    check(glGetError(),"GL wait for NGX");
}
void release() {
    if(!device)return;
    glFinish();
    vkDeviceWaitIdle(device);
    if(generator) NVSDK_NGX_VULKAN_ReleaseFeature(generator);
    generator=nullptr;
    if(feature) NVSDK_NGX_VULKAN_ReleaseFeature(feature);
    feature=nullptr;
    for(auto &image:images) image.destroy();
    inputReady.destroy(); outputReady.destroy();
}
template<typename T> void inputs(T& e,float jx,float jy,int reset){
    e.pInDepth=&images[1].resource;
    e.pInMotionVectors=&images[2].resource;
    e.InRenderSubrectDimensions={width,height};
    e.InJitterOffsetX=jx; e.InJitterOffsetY=jy;
    e.InMVScaleX=e.InMVScaleY=1;
    e.InPreExposure=e.InExposureScale=1;
    e.InReset=reset;
}
}
BRIDGE_API int ngx_resize(unsigned w,unsigned h,unsigned ow,unsigned oh,int rr,int fg) try {
    release();
    width=w; height=h; outW=ow; outH=oh; reconstruction=rr;
    count=fg?8:rr?7:4;
    inputReady.create(); outputReady.create();
    for(unsigned i=0;i<count;i++){
        bool out=i==3 || i==7;
        images[i].create(out?ow:w,out?oh:h,
            i==1?VK_FORMAT_R32_SFLOAT:i==2?VK_FORMAT_R16G16_SFLOAT:VK_FORMAT_R16G16B16A16_SFLOAT,
            i==1?GL_R32F:i==2?GL_RG16F:GL_RGBA16F,out);
        names[i]=images[i].texture;
        layouts[i]=GL_LAYOUT_GENERAL_EXT;
    }
    begin();
    const int flags=NVSDK_NGX_DLSS_Feature_Flags_IsHDR|NVSDK_NGX_DLSS_Feature_Flags_MVLowRes|
                    NVSDK_NGX_DLSS_Feature_Flags_AutoExposure;
    auto quality=w==ow?NVSDK_NGX_PerfQuality_Value_DLAA:NVSDK_NGX_PerfQuality_Value_MaxQuality;
    if(rr){
        NVSDK_NGX_DLSSD_Create_Params c{};
        c.InWidth=w; c.InHeight=h; c.InTargetWidth=ow; c.InTargetHeight=oh;
        c.InPerfQualityValue=quality; c.InFeatureCreateFlags=flags;
        c.InRoughnessMode=NVSDK_NGX_DLSS_Roughness_Mode_Packed;
        c.InUseHWDepth=NVSDK_NGX_DLSS_Depth_Type_HW;
        NGX(NGX_VULKAN_CREATE_DLSSD_EXT1(device,cmd,1,1,&feature,params,&c));
    }else{
        NVSDK_NGX_DLSS_Create_Params c{};
        c.Feature.InWidth=w; c.Feature.InHeight=h; c.Feature.InTargetWidth=ow; c.Feature.InTargetHeight=oh;
        c.Feature.InPerfQualityValue=quality; c.InFeatureCreateFlags=flags;
        NGX(NGX_VULKAN_CREATE_DLSS_EXT1(device,cmd,1,1,&feature,params,&c));
    }
    if(fg){
        if(!fgParams) NGX(NVSDK_NGX_VULKAN_AllocateParameters(&fgParams));
        NVSDK_NGX_DLSSG_Create_Params c{ow,oh,VK_FORMAT_R16G16B16A16_SFLOAT,w,h,false};
        NGX(NGX_VK_CREATE_DLSSG(cmd,1,1,&generator,fgParams,&c));
    }
    submit(true);
    return 0;
} CATCH
BRIDGE_API int ngx_apply(GLuint *textures,float jx,float jy,int reset,float* view,float* projection,float* camera) try {
    begin();
    for(unsigned i=0;i<count;i++)if(i!=3 && i!=7)
        GL(glCopyImageSubData)(textures[i],GL_TEXTURE_2D,0,0,0,0,names[i],GL_TEXTURE_2D,0,0,0,0,width,height,1);
    check(glGetError(),"GL inputs");
    GL(glSignalSemaphoreEXT)(inputReady.gl,0,nullptr,count,names,layouts);
    glFlush();
    check(glGetError(),"GL signal");
    transfer(false);
    if(reconstruction){
        NVSDK_NGX_VK_DLSSD_Eval_Params e{};
        inputs(e,jx,jy,reset);
        e.pInColor=&images[0].resource; e.pInOutput=&images[3].resource;
        e.pInDiffuseAlbedo=&images[4].resource;
        e.pInSpecularAlbedo=&images[5].resource;
        e.pInNormals=&images[6].resource;
        e.pInWorldToViewMatrix=view; e.pInViewToClipMatrix=projection;
        NGX(NGX_VULKAN_EVALUATE_DLSSD_EXT(cmd,feature,params,&e));
    }else{
        NVSDK_NGX_VK_DLSS_Eval_Params e{};
        inputs(e,jx,jy,reset);
        e.Feature.pInColor=&images[0].resource; e.Feature.pInOutput=&images[3].resource;
        NGX(NGX_VULKAN_EVALUATE_DLSS_EXT(cmd,feature,params,&e));
    }
    if(generator && camera) {
        VkMemoryBarrier m{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
        m.srcAccessMask=VK_ACCESS_SHADER_WRITE_BIT; m.dstAccessMask=VK_ACCESS_SHADER_READ_BIT;
        vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
                             0,1,&m,0,nullptr,0,nullptr);
        NVSDK_NGX_VK_DLSSG_Eval_Params e{};
        e.pBackbuffer=&images[3].resource; e.pOutputInterpFrame=&images[7].resource;
        e.pDepth=&images[1].resource; e.pMVecs=&images[2].resource;
        NVSDK_NGX_DLSSG_Opt_Eval_Params opt{};
        memcpy(opt.cameraViewToClip,projection,64);
        memcpy(opt.clipToCameraView,camera,64);
        memcpy(opt.clipToPrevClip,camera+16,64);
        memcpy(opt.prevClipToClip,camera+32,64);
        memcpy(opt.cameraPos,camera+48,12);
        memcpy(opt.cameraRight,camera+51,12);
        memcpy(opt.cameraUp,camera+54,12);
        memcpy(opt.cameraFwd,camera+57,12);
        for(int i=0;i<4;i++)opt.clipToLensClip[i][i]=1;
        opt.jitterOffset[0]=jx; opt.jitterOffset[1]=jy;
        opt.mvecScale[0]=1.f/width; opt.mvecScale[1]=1.f/height;
        opt.cameraNear=.02; opt.cameraFar=4; opt.cameraFOV=2*atan(1.f/fabs(projection[5]));
        opt.cameraAspectRatio=float(outW)/outH;
        opt.cameraMotionIncluded=true; opt.colorBuffersHDR=true; opt.reset=reset;
        opt.depthSubrectSize=opt.mvecsSubrectSize={width,height};
        opt.backbufferSubrectSize=opt.outputInterpSubrectSize={outW,outH};
        NGX(NGX_VK_EVALUATE_DLSSG(cmd,generator,fgParams,&e,&opt));
    }
    submit();
    if(generator && camera)
        GL(glCopyImageSubData)(names[7],GL_TEXTURE_2D,0,0,0,0,textures[7],GL_TEXTURE_2D,0,0,0,0,outW,outH,1);
    GL(glCopyImageSubData)(names[3],GL_TEXTURE_2D,0,0,0,0,textures[3],GL_TEXTURE_2D,0,0,0,0,outW,outH,1);
    check(glGetError(),"GL result");
    return 0;
} CATCH
BRIDGE_API void ngx_close(){
    release();
    if(fgParams) NVSDK_NGX_VULKAN_DestroyParameters(fgParams);
    fgParams=nullptr;
    if(params) NVSDK_NGX_VULKAN_DestroyParameters(params);
    if(initialized) NVSDK_NGX_VULKAN_Shutdown1(device);
    if(device){
        vkDestroyCommandPool(device,pool,nullptr);
        vkDestroyDevice(device,nullptr);
    }
    if(instance)vkDestroyInstance(instance,nullptr);
    params=nullptr; initialized=false; device=nullptr; instance=nullptr; gpu=nullptr; pool=nullptr;
}
